"""Telegram alerts for flight watches.

After each collection, every active watch is matched against fares seen in
the last few hours. A fare is sent only when:
  * it passes the watch filters (route, dates, trip length, price, night, direct),
  * it reaches the watch's minimum discount vs the typical fare (if set),
  * it was not sent before, or dropped >= 5% and >= 30 zł since the last alert,
  * a fresh API query still shows the same or a lower price (re-verification).
At most MAX_PER_WATCH alerts per watch per run.
"""

import html
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.flights.client import Fare, FlightsApiError, TravelpayoutsClient
from app.flights.deals import FlightDeal
from app.flights.service import evaluate_fares, fare_out, matches, row_to_fare
from app.models.flight import FlightFare, FlightWatch, FlightWatchNotification

logger = logging.getLogger(__name__)

MAX_PER_WATCH = 5
REPEAT_DROP_PCT = 5.0
REPEAT_DROP_PLN = 30.0
VERIFY_TOLERANCE = 1.03
# Aviasales keeps prices up to ~7 days; alert only on prices seen by someone recently.
MAX_FOUND_AGE_DAYS = 3


def watch_matches(w: FlightWatch, f: Fare) -> bool:
    if f.origin not in {o.upper() for o in w.origins or []}:
        return False
    return matches(
        f,
        one_way=w.one_way,
        min_days=w.min_days,
        max_days=w.max_days,
        date_from=max(w.date_from or date.min, datetime.now(UTC).date() + timedelta(days=1)),
        date_to=w.date_to,
        direct=w.direct_only,
        max_price=float(w.max_price) if w.max_price is not None else None,
        avoid_night=w.avoid_night,
        destinations={d.upper() for d in w.destinations or []} or None,
        exclude_domestic=not w.destinations,
    )


def passes_deal_threshold(w: FlightWatch, deal: FlightDeal) -> bool:
    if w.min_discount_pct is None:
        return True
    return deal.discount_pct is not None and deal.discount_pct >= w.min_discount_pct


def should_repeat(last_price: Decimal | None, price: Decimal) -> bool:
    if last_price is None:
        return True
    drop = float(last_price - price)
    return drop >= REPEAT_DROP_PLN and drop / float(last_price) * 100 >= REPEAT_DROP_PCT


def is_fresh(f: Fare) -> bool:
    return f.found_on is None or (datetime.now(UTC).date() - f.found_on).days <= MAX_FOUND_AGE_DAYS


async def verify_fare(api: TravelpayoutsClient, f: Fare, accept=None) -> Fare | None:
    """Ask the API again for exactly this route and dates; None if the price is gone.

    ``accept`` filters the fresh itineraries (e.g. the watch's direct / night rules),
    so a cheaper itinerary the watch would reject never replaces the matching one.
    """
    try:
        fresh = await api.prices_for_dates(
            f.origin,
            f.destination,
            departure_at=f.depart_date.isoformat(),
            return_at=f.return_date.isoformat() if f.return_date else None,
            one_way=f.return_date is None,
            limit=30,
        )
    except FlightsApiError as exc:
        logger.warning("Flights: verification failed for %s: %s", f.key, exc)
        return None
    same = [
        x
        for x in fresh
        if x.depart_date == f.depart_date
        and x.return_date == f.return_date
        and is_fresh(x)
        and (accept is None or accept(x))
    ]
    if not same:
        return None
    best = min(same, key=lambda x: x.price)
    if float(best.price) > float(f.price) * VERIFY_TOLERANCE:
        return None
    return best


def format_alert(w: FlightWatch, f: Fare, deal: FlightDeal) -> str:
    o = fare_out(f, deal)
    when = f"{f.depart_date:%d.%m}"
    if f.return_date:
        when += f"–{f.return_date:%d.%m} ({f.trip_days} dni)"
    else:
        when += " (w jedną stronę)"
    lines = [
        f"✈️ <b>{html.escape(o['origin_name'])} → {html.escape(o['destination_name'])}</b>"
        + (f" · {html.escape(o['country'])}" if o.get("country") else ""),
        f"📅 {when}",
        f"💰 <b>{float(f.price):.0f} zł</b> / os."
        + (f" · {deal.label}" if deal.score is not None else ""),
    ]
    if deal.typical_price:
        lines.append(
            f"📉 zwykle ok. {deal.typical_price:.0f} zł ({deal.discount_pct:+.0f}% taniej)".replace(
                "+", ""
            )
        )
    if f.found_on:
        lines.append(f"🕒 cena z wyszukiwania {f.found_on:%d.%m}")
    if f.airline:
        lines.append(
            f"🛫 {html.escape(f.airline)}{' ' + html.escape(f.flight_number) if f.flight_number else ''}"
            + (" · bez przesiadek" if f.transfers == 0 else f" · przesiadki: {f.transfers}")
        )
    for warn in deal.warnings:
        lines.append(f"⚠️ {html.escape(warn['label'])}")
    lines.append(f"🔔 Alert: {html.escape(w.name)}")
    if o["booking_url"]:
        lines.append(f'🔗 <a href="{html.escape(o["booking_url"], quote=True)}">Sprawdź i kup</a>')
    lines.append(
        "<i>Cena z Aviasales, potwierdzona przed wysłaniem. Może się zmienić przy rezerwacji.</i>"
    )
    return "\n".join(lines)


async def run_flight_alerts(session_factory, sender=None, verify: bool = True) -> dict:
    """Evaluate active watches against fresh fares and send Telegram alerts."""
    if sender is None:
        from app.notifications.telegram_bot import telegram_bot_listener

        async def sender(text: str) -> bool:
            if not telegram_bot_listener.is_configured:
                return False
            return await telegram_bot_listener.send_message(
                chat_id="", text=text, disable_web_page_preview=True
            )

    sent = 0
    checked = 0
    since = datetime.now(UTC) - timedelta(hours=6)
    async with session_factory() as session:
        watches = (
            (await session.execute(select(FlightWatch).where(FlightWatch.is_active.is_(True))))
            .scalars()
            .all()
        )
        if not watches:
            return {"watches": 0, "sent": 0}
        origins = {o.upper() for w in watches for o in w.origins or []}
        rows = (
            (
                await session.execute(
                    select(FlightFare).where(
                        FlightFare.observed_at >= since, FlightFare.origin.in_(origins)
                    )
                )
            )
            .scalars()
            .all()
        )
        fares = [row_to_fare(r) for r in rows]
        evaluated = await evaluate_fares(session, fares, calendar_fallback=False)

        api_cm = TravelpayoutsClient() if verify else None
        api = await api_cm.__aenter__() if api_cm else None
        try:
            for w in watches:
                candidates = [
                    (f, d)
                    for f, d in evaluated
                    if watch_matches(w, f) and passes_deal_threshold(w, d)
                ]
                # Best first: by discount when the watch is deal-based, else by price.
                candidates.sort(
                    key=lambda x: (
                        (-(x[1].discount_pct or -999), x[0].price)
                        if w.min_discount_pct is not None
                        else (x[0].price,)
                    )
                )
                # One alert per destination per run.
                seen_dest: set[str] = set()
                notes = {
                    n.fare_key: n
                    for n in (
                        await session.execute(
                            select(FlightWatchNotification).where(
                                FlightWatchNotification.watch_id == w.id
                            )
                        )
                    ).scalars()
                }
                sent_here = 0
                for f, d in candidates:
                    if sent_here >= MAX_PER_WATCH:
                        break
                    if f.destination in seen_dest:
                        continue
                    if not is_fresh(f):
                        continue
                    prev = notes.get(f.key)
                    if not should_repeat(prev.last_price if prev else None, f.price):
                        continue
                    checked += 1
                    final, final_deal = f, d
                    if api is not None:
                        verified = await verify_fare(api, f, accept=lambda x, w=w: watch_matches(w, x))
                        if verified is None:
                            continue
                        if verified.price != f.price:
                            # Always announce the price the API shows now. verify_fare
                            # accepts up to +3%, so keeping the stored (older, lower)
                            # price here would send an amount that no longer exists.
                            final = verified
                            final_deal = (await evaluate_fares(session, [verified], calendar_fallback=False))[0][1]
                            if not passes_deal_threshold(w, final_deal):
                                continue
                            if not should_repeat(prev.last_price if prev else None, final.price):
                                continue
                    if not await sender(format_alert(w, final, final_deal)):
                        continue
                    seen_dest.add(f.destination)
                    sent_here += 1
                    stmt = insert(FlightWatchNotification).values(
                        watch_id=w.id,
                        fare_key=f.key,
                        last_price=final.price,
                        sent_at=datetime.now(UTC),
                    )
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_flight_watch_notification",
                        set_={
                            "last_price": stmt.excluded.last_price,
                            "sent_at": stmt.excluded.sent_at,
                        },
                    )
                    await session.execute(stmt)
                sent += sent_here
            await session.commit()
        finally:
            if api_cm:
                await api_cm.__aexit__(None, None, None)
    return {"watches": len(watches), "checked": checked, "sent": sent}


async def preview_watch(session, w: FlightWatch, limit: int = 10) -> list[dict]:
    """What this watch would match right now (no sending, no verification)."""
    since = datetime.now(UTC) - timedelta(hours=48)
    rows = (
        (
            await session.execute(
                select(FlightFare).where(
                    FlightFare.observed_at >= since,
                    FlightFare.origin.in_([o.upper() for o in w.origins or []]),
                )
            )
        )
        .scalars()
        .all()
    )
    evaluated = await evaluate_fares(
        session, [row_to_fare(r) for r in rows], calendar_fallback=False
    )
    hits = [(f, d) for f, d in evaluated if watch_matches(w, f) and passes_deal_threshold(w, d)]
    best: dict[str, tuple[Fare, FlightDeal]] = {}
    for f, d in hits:
        if f.destination not in best or f.price < best[f.destination][0].price:
            best[f.destination] = (f, d)
    return [fare_out(f, d) for f, d in sorted(best.values(), key=lambda x: x[0].price)[:limit]]
