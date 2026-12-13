"""Changes of an offer's conditions (not its price), in words a user understands.

The import already stores an OfferEvent(kind="product_change") whenever the room,
board, return date, length or flight times of a tracked offer change (see
import_service._update_offer). This module turns those events into labelled
"was -> is" lines for the offer card, the Telegram alert and the plan B view.

The providers do not publish baggage allowances in their listings, so baggage
changes cannot be detected yet.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

FIELD_LABELS = {
    "return_date": "Data powrotu",
    "duration_nights": "Liczba nocy",
    "meal_type": "Wyżywienie",
    "room_code": "Pokój",
    "outbound_time": "Godzina wylotu",
    "return_time": "Godzina powrotu",
}

MEAL_LABELS = {
    "all_inclusive": "All inclusive",
    "full_board": "Pełne wyżywienie",
    "half_board": "Śniadania i obiadokolacje",
    "bed_and_breakfast": "Śniadania",
    "self_catering": "Bez wyżywienia",
    "unknown": "wg oferty",
}


def _show(field: str, value: Any) -> str:
    if value in (None, ""):
        return "brak danych"
    if field == "meal_type":
        return MEAL_LABELS.get(str(value), str(value))
    if field == "return_date":
        try:
            return date.fromisoformat(str(value)).strftime("%d.%m.%Y")
        except ValueError:
            return str(value)
    return str(value)


def describe_change(details: dict | None) -> list[dict]:
    """[{field, label, from, to, text}] for one product_change event's details."""
    if not details:
        return []
    before = details.get("from") or {}
    after = details.get("to") or {}
    out = []
    for field in FIELD_LABELS:
        if field not in before and field not in after:
            continue
        old, new = _show(field, before.get(field)), _show(field, after.get(field))
        if old == new:
            continue
        out.append(
            {
                "field": field,
                "label": FIELD_LABELS[field],
                "from": old,
                "to": new,
                "text": f"{FIELD_LABELS[field]}: {old} → {new}",
            }
        )
    return out


async def condition_changes(
    session: AsyncSession, offer_id, *, since: datetime | None = None, limit: int = 20
) -> list[dict]:
    """Condition changes of one offer, newest first: [{at, changes: [...]}]."""
    from app.models.offer_event import OfferEvent

    stmt = (
        select(OfferEvent)
        .where(OfferEvent.offer_id == offer_id, OfferEvent.kind == "product_change")
        .order_by(OfferEvent.created_at.desc())
        .limit(limit)
    )
    if since is not None:
        stmt = stmt.where(OfferEvent.created_at >= since)
    out = []
    for ev in (await session.execute(stmt)).scalars():
        changes = describe_change(ev.details)
        if changes:
            out.append({"at": ev.created_at, "changes": changes})
    return out


async def recent_change_lines(session: AsyncSession, offer_id, *, days: int = 7, now: datetime) -> list[str]:
    """Plain lines for an alert: what changed in the offer's conditions lately."""
    events = await condition_changes(session, offer_id, since=now - timedelta(days=days), limit=5)
    lines: list[str] = []
    for ev in events:
        lines += [c["text"] for c in ev["changes"]]
    return lines
