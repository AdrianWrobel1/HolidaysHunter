"""Weekly Telegram report (Sunday evening by default).

Sections:
- Potaniało: watched offers whose price is lower than a week ago
- Zniknęło: watched offers that stopped being bookable this week
- Warto kupić: best validated deals that fit the profile (blacklist applied)
- Twoje zakupy: price now vs what was paid
"""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.watchlist import OfferWatchlist
from app.services.app_settings_service import load_alert_settings, load_preferences
from app.services.personal_service import (
    hotel_condition,
    hotel_norm,
    load_blacklist,
    load_watched_hotels,
)
from app.trips.anywhere import package_candidates
from app.trips.purchases import purchase_status
from app.trips.store import (
    WeeklyReportSettings,
    load_purchases,
    load_weekly_settings,
    save_weekly_settings,
)

logger = logging.getLogger(__name__)
WARSAW = ZoneInfo("Europe/Warsaw")


def _zl(v: float | None) -> str:
    return "?" if v is None else f"{round(v):,}".replace(",", " ") + " zł"


def _offer_line(o: Offer) -> str:
    return (
        f"{html.escape(o.hotel_name)} ({html.escape(o.country)}), "
        f"{o.departure_date:%d.%m}, {o.duration_nights} nocy, z {html.escape(canonical_airport(o.departure_city))}"
    )


async def _price_at(session: AsyncSession, offer_ids: list, when: datetime) -> dict:
    """Price per person in force at `when` (last history row before it)."""
    if not offer_ids:
        return {}
    sub = (
        select(PriceHistory.offer_id, func.max(PriceHistory.recorded_at).label("at"))
        .where(PriceHistory.offer_id.in_(offer_ids), PriceHistory.recorded_at <= when)
        .group_by(PriceHistory.offer_id)
        .subquery()
    )
    rows = await session.execute(
        select(PriceHistory.offer_id, PriceHistory.price_per_person).join(
            sub, (PriceHistory.offer_id == sub.c.offer_id) & (PriceHistory.recorded_at == sub.c.at)
        )
    )
    return {oid: float(p) for oid, p in rows.all()}


def _max_pp(prefs) -> float | None:
    """Tighter of the per-person and the whole-trip budget (both are independent limits)."""
    limits = []
    if prefs.budget_pp_max:
        limits.append(float(prefs.budget_pp_max))
    if prefs.budget_total_max:
        limits.append(float(prefs.budget_total_max) / max(1, prefs.adults + prefs.children))
    return min(limits) if limits else None


async def build_report(session: AsyncSession, now: datetime | None = None, max_items: int = 5) -> dict:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=7)
    prefs = await load_preferences(session)
    alerts = await load_alert_settings(session)
    bl = await load_blacklist(session)

    watched = (
        (await session.execute(select(Offer).join(OfferWatchlist, OfferWatchlist.offer_id == Offer.id)))
        .scalars()
        .unique()
        .all()
    )
    old = await _price_at(session, [o.id for o in watched], since)
    cheaper, gone = [], []
    for o in watched:
        if not o.is_available:
            if o.unavailable_since and o.unavailable_since >= since:
                gone.append(o)
            continue
        before = old.get(o.id)
        now_pp = float(o.price_per_person)
        if before and now_pp < before - 1:
            cheaper.append((o, before, now_pp))
    cheaper.sort(key=lambda x: -(x[1] - x[2]))

    # worth buying: the profile's dates/budget/airports, validated deals only
    d_from = prefs.date_from or now.date() + timedelta(days=3)
    d_to = prefs.date_to or now.date() + timedelta(days=150)
    cands = await package_candidates(
        session,
        date_from=max(d_from, now.date() + timedelta(days=1)),
        date_to=d_to,
        nights_min=prefs.nights_min or 5,
        nights_max=prefs.nights_max or 14,
        max_pp=_max_pp(prefs),
        airports=prefs.home_airports,
        meals=prefs.meals or None,
        min_stars=prefs.stars_min,
        countries=prefs.countries or None,
        max_age_hours=48,
        now=now,
    )
    worth, seen = [], set()
    for o in cands:
        if o.deal_score is None or o.deal_score < alerts.good_deal_score:
            continue
        k = (hotel_norm(o.hotel_name), o.country)
        if k in seen:
            continue
        seen.add(k)
        worth.append(o)
        if len(worth) >= max_items:
            break

    hotels = []
    for h in (await load_watched_hotels(session)).hotels:
        if h.country in bl.countries or h.key in {x.key for x in bl.hotels}:
            continue
        best = (
            await session.execute(
                select(Offer)
                .where(hotel_condition(h.name, h.country), Offer.is_available.is_(True), Offer.departure_date > now.date())
                .order_by(Offer.price_per_person)
                .limit(1)
            )
        ).scalars().first()
        hotels.append((h, best))

    purchases = []
    for p in (await load_purchases(session)).items:
        if p.archived or (p.departure_date and p.departure_date < now.date()):
            continue
        purchases.append(await purchase_status(session, p, now.date()))

    return {
        "since": since,
        "now": now,
        "cheaper": cheaper[:max_items],
        "gone": gone[:max_items],
        "worth": worth,
        "hotels": hotels[:max_items],
        "purchases": purchases,
        "counts": {"watched": len(watched), "cheaper": len(cheaper), "gone": len(gone)},
    }


def format_report(r: dict) -> str:
    since: datetime = r["since"].astimezone(WARSAW)
    now: datetime = r["now"].astimezone(WARSAW)
    lines = [f"🗓️ <b>Raport tygodniowy</b> ({since:%d.%m}–{now:%d.%m})", ""]

    lines.append("📉 <b>Potaniało</b>")
    if r["cheaper"]:
        for o, before, now_pp in r["cheaper"]:
            lines.append(f"• {_offer_line(o)}: {_zl(before)} → <b>{_zl(now_pp)}</b>/os. (−{_zl(before - now_pp)})")
    else:
        lines.append("• Nic z obserwowanych nie potaniało.")
    lines.append("")

    lines.append("🚫 <b>Zniknęło</b>")
    if r["gone"]:
        for o in r["gone"]:
            lines.append(f"• {_offer_line(o)}: ostatnio {_zl(float(o.price_per_person))}/os.")
    else:
        lines.append("• Wszystkie obserwowane oferty są dostępne.")
    lines.append("")

    lines.append("🔥 <b>Warto kupić</b>")
    if r["worth"]:
        for o in r["worth"]:
            link = f' · <a href="{html.escape(o.offer_url, quote=True)}">oferta</a>' if o.offer_url else ""
            lines.append(f"• {_offer_line(o)}: <b>{_zl(float(o.price_per_person))}</b>/os., Deal Score {o.deal_score}{link}")
    else:
        lines.append("• Brak sprawdzonych okazji pasujących do Twojego profilu w tym tygodniu.")

    if r["hotels"]:
        lines += ["", "🏨 <b>Obserwowane hotele</b>"]
        for h, best in r["hotels"]:
            if best:
                lines.append(f"• {html.escape(h.name)}: najtaniej {_zl(float(best.price_per_person))}/os. ({best.departure_date:%d.%m})")
            else:
                lines.append(f"• {html.escape(h.name)}: brak dostępnych terminów")

    if r["purchases"]:
        lines += ["", "🛡️ <b>Twoje zakupy</b>"]
        for p in r["purchases"]:
            best = p.get("best_now_pp")
            tail = (
                f" → teraz {_zl(best)}/os., <b>możesz odzyskać ok. {_zl(p['saving_total'])}</b>"
                if p.get("saving_total")
                else (f", teraz {_zl(best)}/os." if best is not None else ", oferta niedostępna u biura")
            )
            lines.append(f"• {html.escape(p['hotel_name'])}: zapłacone {_zl(p['paid_pp'])}/os.{tail}")

    lines += ["", "<i>Ceny z ostatniego importu. Przed zakupem sprawdź cenę u biura.</i>"]
    return "\n".join(lines)


def is_due(cfg: WeeklyReportSettings, now: datetime) -> bool:
    if not cfg.enabled:
        return False
    local = now.astimezone(WARSAW)
    if local.weekday() != cfg.weekday or local.hour < cfg.hour:
        return False
    return cfg.last_sent_at is None or now - cfg.last_sent_at > timedelta(days=5)


async def send_report(session: AsyncSession, sender, now: datetime | None = None, *, force: bool = False) -> dict:
    now = now or datetime.now(UTC)
    cfg = await load_weekly_settings(session)
    if not force and not is_due(cfg, now):
        return {"sent": False, "reason": "not_due"}
    report = await build_report(session, now, cfg.max_items)
    text = format_report(report)
    ok = bool(sender and await sender(text))
    if ok:
        cfg.last_sent_at = now
        await save_weekly_settings(session, cfg)
        await session.commit()
    return {"sent": ok, "reason": None if ok else "telegram_off", "chars": len(text)}


async def telegram_sender(text: str) -> bool:
    from app.core.config import settings
    from app.notifications.telegram_bot import telegram_bot_listener

    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        return False
    if not telegram_bot_listener.get_enabled():
        return False
    # Telegram caps a message at 4096 characters
    if len(text) > 4000:
        text = text[:3990] + "\n…"
    return await telegram_bot_listener.send_message(
        chat_id=settings.telegram_chat_id, text=text, disable_web_page_preview=True
    )


async def hourly_job(session_factory) -> dict:
    """Scheduler entry: purchase price checks every hour, weekly report when due."""
    from app.trips.purchases import run_purchase_checks

    out: dict = {}
    async with session_factory() as session:
        try:
            out["purchases"] = await run_purchase_checks(session, telegram_sender)
        except Exception:
            logger.exception("Purchase checks failed")
            await session.rollback()
    async with session_factory() as session:
        try:
            out["weekly"] = await send_report(session, telegram_sender)
        except Exception:
            logger.exception("Weekly report failed")
    return out
