"""Shared plans: create, add candidates, vote (owner and guests), results, Telegram ping."""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.core.config import settings
from app.deals.value import offer_value
from app.models.offer import Offer
from app.models.together import SharedPlan, SharedPlanItem, SharedPlanVote, SharedPlanVoter
from app.planner.schemas import MEAL_LABELS_PL
from app.together.results import VOTE_LABELS, Favourite, ItemInput, ItemTally, tally

logger = logging.getLogger(__name__)

OWNER_KEY = "owner"
MAX_ITEMS = 20
MAX_VOTERS = 25
VOTE_EMOJI = {2: "❤️", 1: "👍", -1: "👎"}


class PlanError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def new_token() -> str:
    # 128 bits: the link is the only thing protecting the plan
    return secrets.token_urlsafe(16)


def share_url(plan: SharedPlan) -> str | None:
    base = (settings.public_app_url or "").strip().rstrip("/")
    return f"{base}/glosuj/{plan.token}" if base else None


def is_open(plan: SharedPlan, now: datetime | None = None) -> bool:
    if plan.status != "open":
        return False
    if plan.closes_at is not None:
        closes = plan.closes_at if plan.closes_at.tzinfo else plan.closes_at.replace(tzinfo=UTC)
        return closes > (now or datetime.now(UTC))
    return True


# --- offer snapshot ---------------------------------------------------------------------------


def _f(v: Any) -> float | None:
    return float(v) if v is not None else None


def snapshot(offer: Offer) -> dict:
    """What a guest needs to judge an offer. No internal ids or scores."""
    value = offer_value(offer, history=[])
    return {
        "hotel_name": offer.hotel_name,
        "country": offer.country,
        "region": offer.region,
        "city": offer.city,
        "hotel_stars": _f(offer.hotel_stars),
        "hotel_rating": _f(offer.hotel_rating),
        "review_count": offer.review_count,
        "departure_date": offer.departure_date.isoformat(),
        "return_date": offer.return_date.isoformat(),
        "nights": offer.duration_nights,
        "departure_airport": canonical_airport(offer.departure_city),
        "outbound_time": offer.outbound_time,
        "return_time": offer.return_time,
        "adults": offer.adults,
        "children": offer.children,
        "meal_type": offer.meal_type,
        "meal_label": MEAL_LABELS_PL.get(offer.meal_type, offer.meal_type),
        "transport_type": offer.transport_type,
        "provider": offer.provider,
        "price_pp": float(offer.price_per_person),
        "price_total": float(offer.price_total),
        "image_url": offer.image_url,
        "offer_url": offer.offer_url,
        "value_pct": value.get("pct") if value else None,
        "value_amount_pp": value.get("amount_pp") if value else None,
    }


def live_view(item: SharedPlanItem) -> dict:
    """Snapshot updated with the offer's current price and availability."""
    snap = dict(item.snapshot or {})
    o = item.offer
    available = bool(o is not None and o.is_available)
    if o is not None:
        current = snapshot(o)
        start_pp = snap.get("price_pp")
        snap.update(current)
        snap["added_price_pp"] = start_pp
        snap["price_change_pp"] = (
            round(current["price_pp"] - start_pp) if start_pp and available else None
        )
    snap["available"] = available
    return snap


# --- tally ------------------------------------------------------------------------------------


def plan_tally(plan: SharedPlan) -> tuple[dict[str, ItemTally], Favourite]:
    voters = {str(v.id): v.name for v in plan.voters}
    inputs = []
    for it in plan.items:
        view = live_view(it)
        inputs.append(
            ItemInput(
                id=str(it.id),
                title=view.get("hotel_name") or "Oferta",
                price_pp=view.get("price_pp"),
                votes={str(v.voter_id): v.value for v in it.votes},
                available=view["available"],
            )
        )
    ranked, fav = tally(inputs, voters)
    return {t.id: t for t in ranked}, fav


# --- plans ------------------------------------------------------------------------------------


async def get_plan(session: AsyncSession, plan_id: uuid.UUID) -> SharedPlan:
    plan = await session.get(SharedPlan, plan_id)
    if plan is None:
        raise PlanError(404, "Nie ma takiego wspólnego wyboru.")
    return plan


async def plan_by_token(session: AsyncSession, token: str) -> SharedPlan:
    if not token or len(token) > 64:
        raise PlanError(404, "Link jest nieprawidłowy albo wygasł.")
    plan = (
        await session.execute(select(SharedPlan).where(SharedPlan.token == token))
    ).scalar_one_or_none()
    if plan is None or not secrets.compare_digest(plan.token, token):
        raise PlanError(404, "Link jest nieprawidłowy albo wygasł.")
    return plan


async def reload(session: AsyncSession, plan: SharedPlan) -> SharedPlan:
    await session.flush()
    session.expire(plan)
    await session.refresh(plan)
    for it in plan.items:
        await session.refresh(it, ["votes", "offer"])
    return plan


async def create_plan(
    session: AsyncSession,
    *,
    title: str,
    owner_name: str,
    note: str | None = None,
    offer_ids: list[uuid.UUID] | None = None,
    closes_at: datetime | None = None,
) -> SharedPlan:
    plan = SharedPlan(
        token=new_token(),
        title=title.strip()[:120] or "Nasze wakacje",
        # the owner is also a voter, whose name is at most 40 characters
        owner_name=owner_name.strip()[:40] or "Organizator",
        note=(note or "").strip() or None,
        status="open",
        closes_at=closes_at,
    )
    session.add(plan)
    await session.flush()
    session.add(SharedPlanVoter(plan_id=plan.id, voter_key=OWNER_KEY, name=plan.owner_name, is_owner=True))
    await session.flush()
    await session.refresh(plan, ["items", "voters"])
    for oid in offer_ids or []:
        await add_item(session, plan, oid)
    return plan


async def add_item(
    session: AsyncSession, plan: SharedPlan, offer_id: uuid.UUID, note: str | None = None
) -> SharedPlanItem:
    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise PlanError(404, "Nie ma takiej oferty.")
    for it in plan.items:
        if it.offer_id == offer_id:
            return it
    if len(plan.items) >= MAX_ITEMS:
        raise PlanError(409, f"Najwyżej {MAX_ITEMS} ofert w jednym wyborze.")
    item = SharedPlanItem(
        plan_id=plan.id,
        offer_id=offer.id,
        snapshot=snapshot(offer),
        position=max((i.position for i in plan.items), default=-1) + 1,
        note=(note or "").strip()[:300] or None,
    )
    session.add(item)
    await session.flush()
    plan.items.append(item)
    await session.refresh(item, ["votes", "offer"])
    return item


def find_item(plan: SharedPlan, item_id: uuid.UUID) -> SharedPlanItem:
    for it in plan.items:
        if it.id == item_id:
            return it
    raise PlanError(404, "Tej oferty nie ma w tym wyborze.")


# --- voters and votes -------------------------------------------------------------------------


def owner_voter(plan: SharedPlan) -> SharedPlanVoter:
    for v in plan.voters:
        if v.is_owner:
            return v
    raise PlanError(500, "Brak organizatora.")  # created with the plan


def voter_by_key(plan: SharedPlan, key: str | None) -> SharedPlanVoter | None:
    if not key:
        return None
    for v in plan.voters:
        if not v.is_owner and secrets.compare_digest(v.voter_key, key):
            return v
    return None


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())[:40]
    if not name:
        raise PlanError(422, "Podaj imię, żeby inni wiedzieli, kto głosował.")
    return name


async def join(session: AsyncSession, plan: SharedPlan, name: str) -> SharedPlanVoter:
    if not is_open(plan):
        raise PlanError(409, "Głosowanie jest już zamknięte.")
    name = clean_name(name)
    guests = [v for v in plan.voters if not v.is_owner]
    if len(guests) >= MAX_VOTERS:
        raise PlanError(409, "W tym wyborze głosuje już maksymalna liczba osób.")
    taken = {v.name.lower() for v in plan.voters}
    base, n = name, 2
    while name.lower() in taken:
        suffix = f" {n}"
        # keep room for the number, or a 40-character name would never change
        name = base[: 40 - len(suffix)].rstrip() + suffix
        n += 1
    voter = SharedPlanVoter(plan_id=plan.id, voter_key=secrets.token_urlsafe(24), name=name)
    session.add(voter)
    await session.flush()
    plan.voters.append(voter)
    return voter


async def cast_vote(
    session: AsyncSession,
    plan: SharedPlan,
    voter: SharedPlanVoter,
    item_id: uuid.UUID,
    value: int | None,
    comment: str | None,
) -> None:
    """value None removes the vote."""
    if not is_open(plan):
        raise PlanError(409, "Głosowanie jest już zamknięte.")
    if value is not None and value not in VOTE_LABELS:
        raise PlanError(422, "Głos to 2 (bardzo chcę), 1 (tak) albo -1 (nie).")
    item = find_item(plan, item_id)
    existing = next((v for v in item.votes if v.voter_id == voter.id), None)
    comment = (comment or "").strip()[:300] or None
    if value is None:
        if existing is not None:
            await session.delete(existing)
            item.votes.remove(existing)
        return
    if existing is None:
        vote = SharedPlanVote(item_id=item.id, voter_id=voter.id, value=value, comment=comment)
        session.add(vote)
        item.votes.append(vote)
    else:
        existing.value = value
        existing.comment = comment
    await session.flush()


# --- Telegram ---------------------------------------------------------------------------------


def finished_message(plan: SharedPlan, voter: SharedPlanVoter) -> str | None:
    """Text for the owner once a guest has voted on every candidate (None = not yet / told)."""
    total = len(plan.items)
    mine = {v.item_id: v.value for it in plan.items for v in it.votes if v.voter_id == voter.id}
    if voter.is_owner or total == 0 or len(mine) < total or voter.notified_items >= total:
        return None
    _, fav = plan_tally(plan)
    lines = [f"🗳 <b>{_esc(voter.name)}</b> zagłosował(a) w „{_esc(plan.title)}”"]
    for it in plan.items:
        v = mine.get(it.id)
        name = (it.snapshot or {}).get("hotel_name") or "Oferta"
        lines.append(f"{VOTE_EMOJI.get(v, '·')} {_esc(name)}")
    lines.append("")
    lines.append(f"<b>{_esc(fav.headline)}</b>")
    if fav.detail:
        lines.append(_esc(fav.detail))
    base = (settings.public_app_url or "").strip().rstrip("/")
    if base:
        lines.append(f'\n<a href="{base}/wspolnie/{plan.id}">Zobacz wyniki</a>')
    return "\n".join(lines)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def notify_owner(session: AsyncSession, plan: SharedPlan, voter: SharedPlanVoter) -> bool:
    text = finished_message(plan, voter)
    if text is None:
        return False
    voter.notified_items = len(plan.items)
    await session.commit()
    try:
        from app.notifications.telegram_bot import telegram_bot_listener

        return await telegram_bot_listener.send_message(chat_id=settings.telegram_chat_id, text=text)
    except Exception:  # a failed ping must never fail the guest's vote
        logger.exception("Shared plan: Telegram ping failed")
        return False


# --- abuse limits for the public link ---------------------------------------------------------


class WriteLimiter:
    """Sliding window of writes per client and plan (the public link has no login)."""

    def __init__(self, max_writes: int, window_seconds: int) -> None:
        self.max_writes = max_writes
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, now: float | None = None) -> bool:
        """Record a write; False when over the limit."""
        now = now or time.time()
        q = self._hits[key]
        while q and q[0] <= now - self.window_seconds:
            q.popleft()
        if len(q) >= self.max_writes:
            return False
        q.append(now)
        return True


public_write_limiter = WriteLimiter(200, 10 * 60)
