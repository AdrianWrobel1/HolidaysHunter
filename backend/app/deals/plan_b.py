"""Plan B: when a watched offer disappears, show the closest alternatives.

Closest first:
  1. the same hotel on a nearby date or from another airport (same party, similar length),
  2. similar hotels in the same country: same board, similar stars and rating,
     nearby date, similar length, not much more expensive.

Used by the API (offer card / Obserwowane) and by a one-off Telegram message sent
when a watched offer disappears after an import or a price check.
"""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

SAME_HOTEL_DAYS = 21
SAME_HOTEL_NIGHTS = 3
SIMILAR_DAYS = 10
SIMILAR_NIGHTS = 2
SIMILAR_MAX_PRICE_RATIO = Decimal("1.25")
GONE_STATUSES = ("gone_variant", "gone_hotel")
# Plan B is retried until delivered, but only for recent disappearances, so an
# upgrade (or a long Telegram outage) does not flood the chat with old news.
PLAN_B_MAX_AGE = timedelta(days=7)


def _hotel_name(o: Any) -> str:
    return " ".join((o.hotel_name or "").lower().split())


def _signed_pln(diff: Decimal) -> str:
    if abs(diff) < 1:
        return "ta sama cena"
    return f"{'+' if diff > 0 else '−'}{abs(diff):,.0f} zł/os.".replace(",", " ")


def _days(n: int) -> str:
    return "1 dzień" if abs(n) == 1 else f"{abs(n)} dni"


def _why(orig: Any, alt: Any, same_hotel: bool) -> str:
    parts = ["Ten sam hotel" if same_hotel else f"Podobny hotel ({alt.region or alt.country})"]
    shift = (alt.departure_date - orig.departure_date).days
    if shift:
        parts.append(f"wylot {_days(shift)} {'później' if shift > 0 else 'wcześniej'}")
    else:
        parts.append("ten sam dzień wylotu")
    if alt.departure_city != orig.departure_city:
        parts.append(f"wylot: {alt.departure_city}")
    if alt.duration_nights != orig.duration_nights:
        parts.append(f"{alt.duration_nights} nocy")
    if alt.meal_type != orig.meal_type:
        parts.append("inne wyżywienie")
    parts.append(_signed_pln(Decimal(alt.price_per_person) - Decimal(orig.price_per_person)))
    return ", ".join(parts)


def _item(orig: Any, alt: Any, same_hotel: bool) -> dict:
    return {
        "id": str(alt.id),
        "kind": "same_hotel" if same_hotel else "similar",
        "hotel_name": alt.hotel_name,
        "hotel_stars": float(alt.hotel_stars) if alt.hotel_stars is not None else None,
        "hotel_rating": float(alt.hotel_rating) if alt.hotel_rating is not None else None,
        "country": alt.country,
        "region": alt.region,
        "provider": alt.provider,
        "departure_date": alt.departure_date.isoformat(),
        "departure_city": alt.departure_city,
        "duration_nights": alt.duration_nights,
        "meal_type": alt.meal_type,
        "price_per_person": float(alt.price_per_person),
        "price_diff": float(Decimal(alt.price_per_person) - Decimal(orig.price_per_person)),
        "deal_score": alt.deal_score,
        "offer_url": alt.offer_url,
        "image_url": alt.image_url,
        "why": _why(orig, alt, same_hotel),
    }


async def find_plan_b(session: AsyncSession, offer: Any, limit: int = 5) -> dict:
    """{'same_hotel': [...], 'similar': [...]} available alternatives for ``offer``."""
    from app.models.offer import Offer

    today = datetime.now(UTC).date()
    base = [
        Offer.is_available.is_(True),
        Offer.id != offer.id,
        Offer.departure_date > today,
        Offer.adults == offer.adults,
        Offer.children == offer.children,
        Offer.transport_type == offer.transport_type,
    ]
    hotel_match = (
        # hotel_code is each agency's own id (ITAKA supplierObjectId, Anex hotelInc...), so it
        # only identifies the hotel within one provider; across agencies the name decides.
        or_(
            and_(Offer.provider == offer.provider, Offer.hotel_code == offer.hotel_code),
            func.lower(Offer.hotel_name) == offer.hotel_name.lower(),
        )
        if offer.hotel_code
        else func.lower(Offer.hotel_name) == offer.hotel_name.lower()
    )
    same_rows = (
        await session.execute(
            select(Offer).where(
                *base,
                Offer.country == offer.country,
                hotel_match,
                Offer.departure_date.between(
                    offer.departure_date - timedelta(days=SAME_HOTEL_DAYS),
                    offer.departure_date + timedelta(days=SAME_HOTEL_DAYS),
                ),
                Offer.duration_nights.between(
                    offer.duration_nights - SAME_HOTEL_NIGHTS, offer.duration_nights + SAME_HOTEL_NIGHTS
                ),
            )
        )
    ).scalars().all()

    def closeness(o: Any) -> tuple:
        return (
            o.meal_type != offer.meal_type,
            abs((o.departure_date - offer.departure_date).days) + 2 * abs(o.duration_nights - offer.duration_nights),
            float(o.price_per_person),
        )

    same_hotel = [_item(offer, o, True) for o in sorted(same_rows, key=closeness)[:limit]]

    filters = [
        *base,
        Offer.country == offer.country,
        Offer.meal_type == offer.meal_type,
        Offer.departure_date.between(
            offer.departure_date - timedelta(days=SIMILAR_DAYS),
            offer.departure_date + timedelta(days=SIMILAR_DAYS),
        ),
        Offer.duration_nights.between(
            offer.duration_nights - SIMILAR_NIGHTS, offer.duration_nights + SIMILAR_NIGHTS
        ),
        Offer.price_per_person <= Decimal(offer.price_per_person) * SIMILAR_MAX_PRICE_RATIO,
        func.lower(Offer.hotel_name) != offer.hotel_name.lower(),
    ]
    if offer.hotel_stars is not None:
        filters.append(Offer.hotel_stars.between(float(offer.hotel_stars) - 0.5, float(offer.hotel_stars) + 0.5))
    if offer.hotel_rating is not None:
        filters.append(or_(Offer.hotel_rating.is_(None), Offer.hotel_rating >= float(offer.hotel_rating) - 0.5))
    similar_rows = (await session.execute(select(Offer).where(*filters))).scalars().all()

    def similar_rank(o: Any) -> tuple:
        return (
            o.region != offer.region,
            -(o.deal_score or 0),
            abs((o.departure_date - offer.departure_date).days),
            float(o.price_per_person),
        )

    seen: set[str] = set()
    similar = []
    for o in sorted(similar_rows, key=similar_rank):
        key = _hotel_name(o)
        if key in seen:
            continue  # one line per hotel: its closest variant
        seen.add(key)
        similar.append(_item(offer, o, False))
        if len(similar) >= limit:
            break
    return {"same_hotel": same_hotel, "similar": similar}


def format_plan_b_message(offer: Any, plan: dict, max_items: int = 3) -> str:
    e = html.escape
    lines = [
        "<b>😕 Obserwowana oferta zniknęła</b>",
        f"🏨 {e(offer.hotel_name)} · {offer.departure_date:%d.%m.%Y} · {offer.duration_nights} nocy · "
        f"{e(offer.departure_city)} · było {float(offer.price_per_person):,.0f} zł/os.".replace(",", " "),
    ]
    items = (plan["same_hotel"] + plan["similar"])[:max_items]
    if not items:
        lines += ["", "Nie mamy teraz nic podobnego. Damy znać, jeśli oferta wróci."]
        return "\n".join(lines)
    lines += ["", "<b>Plan B:</b>"]
    for it in items:
        price = f"{it['price_per_person']:,.0f} zł/os.".replace(",", " ")
        link = f' · <a href="{e(it["offer_url"], quote=True)}">oferta</a>' if it.get("offer_url") else ""
        lines.append(f"• <b>{e(it['hotel_name'])}</b>, {price}{link}\n  {e(it['why'])}")
    return "\n".join(lines)


async def notify_gone_watched(session: AsyncSession, *, since: datetime | None = None, sender=None) -> int:
    """Send plan B once for each watched offer that disappeared and has no plan B yet.

    Selected by the delivery marker (plan_b_sent_at), so a message that failed, or an
    offer marked gone by a manual price check, is picked up by the next run. ``since``
    defaults to PLAN_B_MAX_AGE ago.
    """
    since = since or datetime.now(UTC) - PLAN_B_MAX_AGE
    from app.deals.alerts import _default_sender, _ignored_offer_ids
    from app.models.offer import Offer
    from app.models.watchlist import OfferWatchlist

    rows = (
        await session.execute(
            select(OfferWatchlist, Offer)
            .join(Offer, Offer.id == OfferWatchlist.offer_id)
            .where(
                Offer.is_available.is_(False),
                Offer.availability_status.in_(GONE_STATUSES),
                Offer.unavailable_since >= since,
                Offer.departure_date > datetime.now(UTC).date(),
                OfferWatchlist.plan_b_sent_at.is_(None),
            )
        )
    ).all()
    if not rows:
        return 0
    ignored = await _ignored_offer_ids(session, [w.offer_id for w, _ in rows])
    send = sender or (lambda text: _default_sender(text, None))
    sent = 0
    now = datetime.now(UTC)
    for watch, offer in rows:
        if offer.id in ignored:
            continue
        plan = await find_plan_b(session, offer)
        try:
            ok = await send(format_plan_b_message(offer, plan))
        except Exception:
            logger.exception("Plan B message for %s failed", offer.id)
            ok = False
        if ok:
            watch.plan_b_sent_at = now
            sent += 1
    await session.flush()
    return sent
