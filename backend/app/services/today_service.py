"""The "Dziś" screen: what changed since the last visit.

Sections: watched offers that got cheaper (or disappeared), price errors bookable now,
new deals for you, alerts sent, and the countdown to the nearest bought trip.

"Last visit" is kept on the server (app_settings), so the phone and the computer share
it. A visit counts as new after VISIT_GAP of inactivity: opening the screen several
times in one sitting keeps showing the same changes instead of an empty page.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.deals.price_errors import active_price_errors
from app.models.alert_event import AlertEvent
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.watchlist import OfferWatchlist
from app.services.app_settings_service import load_alert_settings, load_preferences
from app.services.personal_service import load_blacklist
from app.trips.checklist import checklist, upcoming
from app.trips.store import TODAY_VISITS_KEY, load_json, load_purchases, load_travel_documents, save_json

VISIT_GAP = timedelta(minutes=30)
FIRST_VISIT_LOOKBACK = timedelta(days=3)
MAX_LOOKBACK = timedelta(days=30)


class Visits(BaseModel):
    last_seen_at: datetime | None = None  # last time the screen was open
    since: datetime | None = None  # start of the period shown (previous visit)


async def touch_visit(session: AsyncSession, now: datetime) -> datetime:
    """Record this visit and return the moment changes are counted from."""
    raw = await load_json(session, TODAY_VISITS_KEY)
    v = Visits.model_validate(raw) if raw else Visits()
    if v.last_seen_at is None:
        v.since = now - FIRST_VISIT_LOOKBACK
    elif now - v.last_seen_at > VISIT_GAP:
        v.since = v.last_seen_at  # a new sitting: show what happened since the previous one
    elif v.since is None:
        v.since = now - FIRST_VISIT_LOOKBACK
    v.last_seen_at = now
    await save_json(session, TODAY_VISITS_KEY, v.model_dump(mode="json"))
    return max(v.since, now - MAX_LOOKBACK)


def _offer(o: Offer) -> dict:
    return OfferResponse.model_validate(o).model_dump(mode="json")


async def _watched_changes(session: AsyncSession, since: datetime) -> tuple[list[dict], list[dict]]:
    from app.trips.weekly import _price_at

    watched = (
        (await session.execute(select(Offer).join(OfferWatchlist, OfferWatchlist.offer_id == Offer.id)))
        .scalars()
        .unique()
        .all()
    )
    before = await _price_at(session, list(watched), since)
    drops, gone = [], []
    for o in watched:
        if not o.is_available:
            if o.unavailable_since and o.unavailable_since >= since:
                gone.append({"offer": _offer(o), "since": o.unavailable_since.isoformat()})
            continue
        was = before.get(o.id)
        now_pp = float(o.price_per_person)
        if was and now_pp < was - 1:
            drops.append(
                {
                    "offer": _offer(o),
                    "before_pp": round(was),
                    "now_pp": round(now_pp),
                    "drop_pp": round(was - now_pp),
                    "drop_pct": round((was - now_pp) / was * 100, 1),
                }
            )
    drops.sort(key=lambda x: -x["drop_pp"])
    return drops, gone


async def _alerts(session: AsyncSession, since: datetime, limit: int = 20) -> tuple[list[dict], int]:
    rows = (
        (
            await session.execute(
                select(AlertEvent)
                .where(AlertEvent.triggered_at >= since)
                .order_by(AlertEvent.triggered_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    total = (
        await session.execute(select(func.count()).select_from(AlertEvent).where(AlertEvent.triggered_at >= since))
    ).scalar_one()
    out = []
    for a in rows:
        meta = a.metadata_json or {}
        out.append(
            {
                "id": str(a.id),
                "alert_type": a.alert_type,
                "message": a.message,
                "triggered_at": a.triggered_at.isoformat(),
                "is_read": a.is_read,
                "previous_price": meta.get("previous_price"),
                "current_price": meta.get("current_price"),
                "offer": _offer(a.offer) if a.offer else None,
            }
        )
    return out, int(total)


async def _new_for_you(session: AsyncSession, since: datetime, limit: int = 8) -> list[dict]:
    from app.api.deals import for_me_offers

    changed_since = select(PriceHistory.offer_id).where(PriceHistory.recorded_at >= since)
    res = await for_me_offers(
        session,
        limit,
        extra_conditions=[or_(Offer.first_seen_at >= since, Offer.id.in_(changed_since))],
    )
    return [d.model_dump(mode="json") for d in res.offers]


async def _price_errors(session: AsyncSession, now: datetime, limit: int = 6) -> list[dict]:
    from app.core.party import party_from_preferences
    from app.api.deals import _party_conditions

    cfg = await load_alert_settings(session)
    prefs = await load_preferences(session)
    party = party_from_preferences(prefs)
    extra = [*(await load_blacklist(session)).conditions(), *_party_conditions(party, now.date())]
    if party is None:
        extra.append(Offer.party_key == "")
    else:
        extra.append(Offer.party_key.like(f"{party.adults}+{party.children}%"))
    found = await active_price_errors(session, cfg, extra_conditions=extra, now=now, limit=limit)
    return [{"offer": _offer(o), "signal": sig.to_json()} for o, sig in found]


async def _trips(session: AsyncSession, today: date) -> list[dict]:
    docs = await load_travel_documents(session)
    out = []
    for p in upcoming((await load_purchases(session)).items, today)[:3]:
        cl = checklist(p, docs, today)
        cl.pop("items")
        out.append(cl)
    return out


async def build_today(session: AsyncSession, *, mark_seen: bool = True, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    if mark_seen:
        since = await touch_visit(session, now)
        await session.commit()
    else:
        raw = await load_json(session, TODAY_VISITS_KEY)
        v = Visits.model_validate(raw) if raw else Visits()
        since = v.since or now - FIRST_VISIT_LOOKBACK
    drops, gone = await _watched_changes(session, since)
    alerts, alerts_total = await _alerts(session, since)
    errors = await _price_errors(session, now)
    error_ids = {e["offer"]["id"] for e in errors}
    # a price error is already shown above; do not repeat it among new deals
    new = [n for n in await _new_for_you(session, since) if n["offer"]["id"] not in error_ids]
    trips = await _trips(session, now.date())
    last_import = (await session.execute(select(func.max(Offer.last_seen_at)))).scalar_one_or_none()
    return {
        "since": since.isoformat(),
        "now": now.isoformat(),
        "last_import_at": last_import.isoformat() if last_import else None,
        "counts": {
            "watched_drops": len(drops),
            "watched_gone": len(gone),
            "new_for_you": len(new),
            "price_errors": len(errors),
            "alerts": alerts_total,
        },
        "watched_drops": drops[:10],
        "watched_gone": gone[:5],
        "price_errors": errors,
        "new_for_you": new,
        "alerts": alerts,
        "trips": trips,
    }
