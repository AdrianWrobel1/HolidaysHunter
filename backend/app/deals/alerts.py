"""Telegram alerts for watched offers and saved searches (travel profiles).

Runs after every import over the offers that import saw. Rules:

Watched offer  -> message when its price falls at least WATCH_MIN_DROP_PCT and
                  WATCH_MIN_DROP_PLN per person below the last price we told
                  the user about (or the price when it was watched).
Saved search   -> message once when a matching offer is a real deal (deal
                  score >= the profile's threshold), and again only if that
                  offer then gets meaningfully cheaper.

Every candidate must pass app.deals.validation first. Variants of the same
hotel and date (other airports, other agencies) are merged into one message,
and each saved search sends at most MAX_PER_PROFILE messages per import plus
one summary line for the rest.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deals.conditions import recent_change_lines
from app.deals.value import offer_value
from app.deals.validation import validate_offer
from app.deals.verify import Fetcher, check_line, verify_offers
from app.models.alert_event import AlertEvent
from app.models.enums import AlertType
from app.models.offer import Offer
from app.models.saved_search_notification import SavedSearchNotification
from app.models.travel_profile import TravelProfile
from app.models.watchlist import OfferIgnore, OfferWatchlist
from app.services.app_settings_service import AlertSettings, load_alert_settings, policy_min_score
from app.services.scoring_service import offer_matches_profile

logger = logging.getLogger(__name__)

# Defaults; the values actually used come from AlertSettings (editable in Ustawienia).
WATCH_MIN_DROP_PCT = 2.0
WATCH_MIN_DROP_PLN = 30.0
SEARCH_MIN_DROP_PCT = 3.0
SEARCH_MIN_DROP_PLN = 50.0
MAX_PER_PROFILE = 5

# Minimum deal score for a saved-search alert, by the profile's notification policy.
POLICY_MIN_SCORE: dict[str, int | None] = {
    "MUST_SEE_ONLY": 80,  # only "Super okazja"
    "HIGH_AND_MUST_SEE": 62,  # "Dobra cena" and better (default)
    "ALL_ALERTS": 0,  # every validated, scored match
    "DAILY_DIGEST": None,  # no instant messages
}

_MEAL_LABELS = {
    "all_inclusive": "All inclusive",
    "full_board": "Pełne wyżywienie",
    "half_board": "Śniadania i obiadokolacje",
    "bed_and_breakfast": "Śniadania",
    "self_catering": "Bez wyżywienia",
    "unknown": "Wyżywienie wg oferty",
}


@dataclass
class PendingAlert:
    offer: Offer
    alert_type: AlertType
    headline: str
    lines: list[str] = field(default_factory=list)
    profile: TravelProfile | None = None
    previous_price: Decimal | None = None
    # advances the "already told the user" state; called only after delivery
    mark_sent: Callable[[], None] | None = None
    # price confirmation and changed conditions, filled in just before sending
    trust_lines: list[str] = field(default_factory=list)


def _pln(value) -> str:
    return f"{float(value):,.0f}".replace(",", " ") + " zł"


def package_key(o: Offer) -> tuple:
    """Same package sold from another airport or agency shares this key.

    Different transport, board or travellers are different packages, so they
    never replace each other or share a notification baseline.
    """
    return (
        o.country,  # region spelling differs between agencies, country does not
        " ".join((o.hotel_name or "").lower().split()),
        o.departure_date,
        o.duration_nights,
        o.transport_type,
        o.meal_type,
        o.adults,
        o.children,
        getattr(o, "party_key", "") or "",
    )


def format_offer_message(alert: PendingAlert) -> str:
    o = alert.offer
    e = html.escape
    stars = f" {'⭐' * int(o.hotel_stars)}" if o.hotel_stars else ""
    rating = f" · ocena {float(o.hotel_rating):.1f}/10" if o.hotel_rating else ""
    place = e(o.country) + (f", {e(o.region)}" if o.region else "")
    people = f"{o.adults} dorosłych" + (f" + {o.children} dzieci" if o.children else "")
    if getattr(o, "child_ages", None):
        people += f" ({', '.join(str(a) for a in o.child_ages)} l.)"
    lines = [f"<b>{e(alert.headline)}</b>"]
    if alert.profile is not None:
        lines.append(f"🔎 Wyszukiwanie: {e(alert.profile.name)}")
    lines += [
        "",
        f"🏨 <b>{e(o.hotel_name)}</b>{stars}{rating}",
        f"📍 {place}",
        f"📅 {o.departure_date:%d.%m.%Y} · {o.duration_nights} nocy · wylot: {e(o.departure_city)}",
        f"🍽 {_MEAL_LABELS.get(o.meal_type, e(o.meal_type))} · 👥 {people}",
        (
            f"💰 <b>{_pln(o.price_total)} za całą rodzinę</b> (śr. {_pln(o.price_per_person)}/os.) · {e(o.provider.upper())}"
            if getattr(o, "party_key", "")
            else f"💰 <b>{_pln(o.price_per_person)}/os.</b> ({_pln(o.price_total)} razem) · {e(o.provider.upper())}"
        ),
    ]
    value = offer_value(o)
    if value and value["pct"] >= 1:
        lines.append(
            f"🏷 <b>−{value['pct']:.0f}% · {_pln(value['amount_pp'])} taniej niż zwykle</b> ({e(value['proof'])})"
        )
    if alert.trust_lines:
        lines += [e(x) for x in alert.trust_lines]
    if alert.lines:
        lines.append("")
        lines += [f"• {e(x)}" for x in alert.lines]
    if o.offer_url:
        lines += ["", f'🔗 <a href="{e(o.offer_url, quote=True)}">Zobacz ofertę w biurze</a>']
    return "\n".join(lines)


def _deal_lines(o: Offer) -> list[str]:
    details = o.deal_details or {}
    lines = list(details.get("reasons") or [])
    rec = ((details.get("forecast") or {}).get("recommendation")) or {}
    p = (details.get("forecast") or {}).get("p") or {}
    if rec.get("action") in ("buy_now", "wait") and p:
        lines.append(
            f"{rec['label']}: szansa spadku w 7 dni {p.get('drop', 0) * 100:.0f}%, "
            f"wzrostu {p.get('rise', 0) * 100:.0f}%, zniknięcia {p.get('gone', 0) * 100:.0f}%."
        )
    return lines


async def _ignored_offer_ids(session: AsyncSession, offer_ids: Sequence) -> set:
    if not offer_ids:
        return set()
    rows = await session.execute(select(OfferIgnore.offer_id).where(OfferIgnore.offer_id.in_(offer_ids)))
    return {r for (r,) in rows}


def _watch_marker(row: OfferWatchlist, price: Decimal, score: int | None) -> Callable[[], None]:
    def mark() -> None:
        row.last_notified_price = price
        row.last_notified_deal_score = score

    return mark


def _search_marker(
    session: AsyncSession, profile: TravelProfile, offer: Offer, state: dict, now: datetime
) -> Callable[[], None]:
    def mark() -> None:
        s = state.get(offer.id)
        if s is None:
            s = SavedSearchNotification(
                profile_id=profile.id,
                offer_id=offer.id,
                last_price_per_person=Decimal(offer.price_per_person),
                last_deal_score=offer.deal_score,
                notified_at=now,
            )
            session.add(s)
            state[offer.id] = s
        else:
            s.last_price_per_person = Decimal(offer.price_per_person)
            s.last_deal_score = offer.deal_score
            s.notified_at = now

    return mark


async def _watch_alerts(
    session: AsyncSession, offers: dict, now: datetime, cfg: AlertSettings | None = None
) -> list[PendingAlert]:
    cfg = cfg or AlertSettings()
    rows = (
        await session.execute(select(OfferWatchlist).where(OfferWatchlist.offer_id.in_(list(offers))))
    ).scalars().all()
    out: list[PendingAlert] = []
    ignored = await _ignored_offer_ids(session, [r.offer_id for r in rows])
    for row in rows:
        if row.offer_id in ignored:
            continue  # "Ignoruj" wins over an older "Obserwuj"
        offer = offers[row.offer_id]
        current = Decimal(offer.price_per_person)
        if row.last_notified_price is None:
            row.last_notified_price = current
            continue
        baseline = Decimal(row.last_notified_price)
        drop = baseline - current
        if baseline <= 0 or drop <= 0:
            continue
        drop_pct = float(drop / baseline * 100)
        if drop_pct < cfg.watch_min_drop_pct or float(drop) < cfg.watch_min_drop_pln:
            continue
        check = validate_offer(offer, now=now)
        if not check.ok:
            logger.info("Watch alert held for %s: %s", offer.id, "; ".join(check.problems))
            continue
        out.append(
            PendingAlert(
                offer=offer,
                alert_type=AlertType.PRICE_DROP,
                headline=f"📉 Obserwowana oferta potaniała o {drop_pct:.0f}%",
                lines=[f"Było {_pln(baseline)}/os., teraz {_pln(current)}/os.", *_deal_lines(offer)],
                previous_price=baseline,
                mark_sent=_watch_marker(row, current, offer.deal_score),
            )
        )
    return out


async def _back_in_stock_alerts(
    session: AsyncSession, reappeared: Sequence[Offer], now: datetime
) -> list[PendingAlert]:
    """Watched offers that disappeared and are bookable again."""
    by_id = {o.id: o for o in reappeared if o.id is not None}
    if not by_id:
        return []
    rows = (
        await session.execute(select(OfferWatchlist).where(OfferWatchlist.offer_id.in_(list(by_id))))
    ).scalars().all()
    ignored = await _ignored_offer_ids(session, [r.offer_id for r in rows])
    out: list[PendingAlert] = []
    for row in rows:
        row.plan_b_sent_at = None  # it may disappear again; then plan B is sent again
        if row.offer_id in ignored:
            continue
        offer = by_id[row.offer_id]
        check = validate_offer(offer, now=now)
        if not check.ok:
            logger.info("Back-in-stock alert held for %s: %s", offer.id, "; ".join(check.problems))
            continue
        current = Decimal(offer.price_per_person)

        def mark(row=row, current=current, offer=offer) -> None:
            row.last_notified_price = current
            row.last_notified_deal_score = offer.deal_score

        out.append(
            PendingAlert(
                offer=offer,
                alert_type=AlertType.REAPPEARED,
                headline="🔁 Obserwowana oferta znów dostępna",
                lines=[f"Cena teraz {_pln(current)}/os.", *_deal_lines(offer)],
                previous_price=Decimal(row.last_notified_price) if row.last_notified_price else None,
                mark_sent=mark,
            )
        )
    return out


async def _search_alerts(
    session: AsyncSession, offers: dict, now: datetime, cfg: AlertSettings | None = None
) -> tuple[list[PendingAlert], list[tuple[str, list[Callable[[], None]]]]]:
    cfg = cfg or AlertSettings()
    profiles = (
        await session.execute(select(TravelProfile).where(TravelProfile.is_active.is_(True)))
    ).scalars().all()
    if not profiles:
        return [], []
    ignored = await _ignored_offer_ids(session, list(offers))
    alerts: list[PendingAlert] = []
    summaries: list[tuple[str, list[Callable[[], None]]]] = []

    for profile in profiles:
        min_score = policy_min_score(profile.notification_policy, cfg)
        if min_score is None:
            continue
        matching = [
            o for o in offers.values()
            if o.id not in ignored and offer_matches_profile(o, profile)
        ]
        if not matching:
            continue
        state_rows = (
            await session.execute(
                select(SavedSearchNotification, Offer)
                .join(Offer, Offer.id == SavedSearchNotification.offer_id)
                .where(SavedSearchNotification.profile_id == profile.id)
            )
        ).all()
        state_by_offer = {s.offer_id: s for s, _ in state_rows}
        # cheapest price already announced for each hotel/date of this search
        announced: dict[tuple, Decimal] = {}
        for s, o in state_rows:
            k = package_key(o)
            announced[k] = min(announced.get(k, s.last_price_per_person), s.last_price_per_person)

        # one candidate per hotel/date: the cheapest valid variant
        best: dict[tuple, Offer] = {}
        for o in matching:
            if o.deal_score is None:
                continue
            if not validate_offer(o, now=now).ok:
                continue
            k = package_key(o)
            if k not in best or o.price_per_person < best[k].price_per_person:
                best[k] = o

        candidates: list[PendingAlert] = []
        for k, o in best.items():
            current = Decimal(o.price_per_person)
            # cheapest price already announced for this hotel/date, whichever
            # airport/agency variant it was announced for
            prev_price = announced.get(k)
            if prev_price is None:
                if o.deal_score < min_score:
                    continue
                label = (o.deal_details or {}).get("label") or "Okazja"
                candidates.append(
                    PendingAlert(
                        offer=o,
                        alert_type=AlertType.NEW_MATCH,
                        headline=f"🔥 {label} ({o.deal_score}/100)",
                        lines=_deal_lines(o),
                        profile=profile,
                    )
                )
            else:
                drop = Decimal(prev_price) - current
                if prev_price <= 0 or drop <= 0:
                    continue
                drop_pct = float(drop / Decimal(prev_price) * 100)
                if drop_pct < cfg.search_min_drop_pct or float(drop) < cfg.search_min_drop_pln:
                    continue
                candidates.append(
                    PendingAlert(
                        offer=o,
                        alert_type=AlertType.PRICE_DROP,
                        headline=f"📉 Potaniała o {drop_pct:.0f}% od ostatniego powiadomienia",
                        lines=[f"Było {_pln(prev_price)}/os., teraz {_pln(current)}/os.", *_deal_lines(o)],
                        profile=profile,
                        previous_price=Decimal(prev_price),
                    )
                )

        for a in candidates:
            a.mark_sent = _search_marker(session, profile, a.offer, state_by_offer, now)
        candidates.sort(key=lambda a: (-(a.offer.deal_score or 0), float(a.offer.price_per_person)))
        alerts += candidates[: cfg.max_per_search]
        rest = candidates[cfg.max_per_search :]
        if rest:
            summaries.append(
                (
                    f"🔎 <b>{html.escape(profile.name)}</b>: jeszcze {len(rest)} pasujących "
                    "okazji, zobacz je w aplikacji.",
                    [a.mark_sent for a in rest],
                )
            )
    return alerts, summaries


Sender = Callable[[str, dict | None], Awaitable[bool]]


async def _default_sender(text: str, reply_markup: dict | None) -> bool:
    from app.core.config import settings
    from app.notifications.telegram_bot import telegram_bot_listener

    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        return False
    if not telegram_bot_listener.get_enabled():
        return False
    return await telegram_bot_listener.send_message(
        chat_id=settings.telegram_chat_id,
        text=text,
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )


def _keyboard(offer_id) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "👀 Obserwuj", "callback_data": f"watch:{offer_id}"},
                {"text": "🙈 Ignoruj", "callback_data": f"ignore:{offer_id}"},
            ]
        ]
    }


async def evaluate_deal_alerts(
    session: AsyncSession,
    offers: Sequence[Offer],
    *,
    now: datetime | None = None,
    sender: Sender | None = None,
    reappeared: Sequence[Offer] = (),
    fetch: Fetcher | None = None,
) -> list[AlertEvent]:
    """Find, record (AlertEvent) and send alerts for the offers an import just saw."""
    now = now or datetime.now(UTC)
    by_id = {o.id: o for o in offers if o.id is not None}
    if not by_id:
        return []
    cfg = await load_alert_settings(session)
    back = await _back_in_stock_alerts(session, reappeared, now)
    back_ids = {a.offer.id for a in back}
    pending = back + [
        a for a in await _watch_alerts(session, by_id, now, cfg) if a.offer.id not in back_ids
    ]
    search_alerts, summaries = await _search_alerts(session, by_id, now, cfg)
    # a watched-offer alert already covers that offer
    watched = {a.offer.id: a for a in pending}
    for a in search_alerts:
        w = watched.get(a.offer.id)
        if w is None:
            pending.append(a)
            continue
        # one message for the offer; delivering it also counts for the search
        first, second = w.mark_sent, a.mark_sent

        def both(first=first, second=second) -> None:
            for mark in (first, second):
                if mark:
                    mark()

        w.mark_sent = both

    # Price confirmation gate: an alert goes out only for a price the agency still
    # shows. Offers an import saw moments ago count as confirmed by that import;
    # older ones are read again. Changed / gone / unverifiable offers are held (the
    # row is updated, so the next import judges the new price on its own merits).
    checks = await verify_offers(session, [a.offer for a in pending], fetch=fetch, now=now)
    confirmed: list[PendingAlert] = []
    for a in pending:
        check = checks.get(a.offer.id)
        if check is None or check.status != "confirmed":
            logger.info(
                "Alert held for %s: price check %s %s",
                a.offer.id, check.status if check else "missing", check.note if check else "",
            )
            continue
        line = check_line(a.offer, now)
        if line:
            a.trust_lines.append(line)
        for change in await recent_change_lines(session, a.offer.id, now=now):
            a.trust_lines.append(f"⚠️ Zmiana warunków: {change}")
        confirmed.append(a)
    pending = confirmed

    # State advances and an AlertEvent is stored only for messages that were
    # actually delivered, so a Telegram outage (or Telegram switched off)
    # delays an alert to the next import instead of swallowing it.
    send = sender or _default_sender
    events: list[AlertEvent] = []
    for a in pending:
        text = format_offer_message(a)
        try:
            delivered = await send(text, _keyboard(a.offer.id))
        except Exception:
            logger.exception("Sending alert for offer %s failed", a.offer.id)
            delivered = False
        if not delivered:
            continue
        if a.mark_sent:
            a.mark_sent()
        event = AlertEvent(
            offer_id=a.offer.id,
            profile_id=a.profile.id if a.profile else None,
            alert_type=a.alert_type.value,
            message=(a.headline + " · " + a.offer.hotel_name)[:1000],
            priority_score=a.offer.deal_score,
            priority_level=(a.offer.deal_details or {}).get("label"),
            reasons_json={"reasons": a.lines},
            metadata_json={
                "profile_name": a.profile.name if a.profile else None,
                "previous_price": str(a.previous_price) if a.previous_price is not None else None,
                "current_price": str(a.offer.price_per_person),
                "deal": a.offer.deal_details,
                "price_check": a.offer.price_check_details,
                "telegram_text": text,
            },
        )
        session.add(event)
        events.append(event)
    for line, markers in summaries:
        try:
            delivered = await send(line, None)
        except Exception:
            logger.exception("Sending alert summary failed")
            delivered = False
        if delivered:
            for mark in markers:
                mark()
    await session.flush()
    if events:
        logger.info("Deal alerts: %d delivered", len(events))
    return events
