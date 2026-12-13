"""Watch an offer from a pasted link: match it to our data, read its page, keep its price.

Flow for a new link:
1. parse the URL (links.py) - provider, external_id / url key, hotel, date, airport...
2. find the same offer among imported ones (exact id > same trip > same hotel);
   a match is added to the regular watchlist, so the usual Telegram alerts apply;
3. otherwise read the agency page (page.py) and keep the price on the watch itself.

After every import pending links of that provider are matched again, and a scheduler job
re-checks every active link (rows: from the Offer; page-only: from the page).
"""

from __future__ import annotations

import html as html_lib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.linkwatch.links import OfferLink, parse_offer_link
from app.linkwatch.page import PageResult, read_offer_page
from app.models.link_watch import LinkWatch, LinkWatchPrice
from app.models.offer import Offer

logger = logging.getLogger(__name__)

PageReader = Callable[[OfferLink], Awaitable[PageResult]]
Sender = Callable[[str, dict | None], Awaitable[bool]]

PAGE_CHECK_EVERY = timedelta(hours=6)
SAME_PRICE_POINT_EVERY = timedelta(hours=24)
MAX_PAGE_READS_PER_RUN = 15


def owner_chat_id() -> str:
    from app.core.config import settings

    return settings.telegram_chat_id or "app"


def link_key(link: OfferLink) -> str:
    if link.external_id:
        return f"{link.provider.value}:id:{link.external_id}"[:600]
    if link.url_key and link.provider.value == "rainbow":
        return f"{link.provider.value}:key:{link.url_key}"[:600]
    if link.external_id_prefix:
        extra = (
            f":{link.departure_date or ''}:{link.nights or ''}:{link.airport or ''}:{link.meal_type or ''}"
        )
        return f"{link.provider.value}:pfx:{link.external_id_prefix}{extra}"[:600]
    return f"{link.provider.value}:url:{link.url.split('#')[0]}"[:600]


# --- matching ---------------------------------------------------------------------------------


def _rank(o: Offer, link: OfferLink) -> tuple:
    """Sort key: available first, same airport, same board, cheaper."""
    return (
        not o.is_available,
        bool(link.airport) and canonical_airport(o.departure_city) != link.airport,
        bool(link.meal_type) and o.meal_type != link.meal_type,
        bool(link.adults) and o.adults != link.adults,
        o.price_per_person,
    )


def _fits_trip(o: Offer, link: OfferLink) -> bool:
    """Everything the link states about the trip must hold (the ranking only orders matches)."""
    return (
        (not link.departure_date or o.departure_date == link.departure_date)
        and (not link.nights or o.duration_nights == link.nights)
        and (not link.airport or canonical_airport(o.departure_city) == link.airport)
        and (not link.meal_type or o.meal_type == link.meal_type)
        # a price for another party is another offer
        and (not link.adults or o.adults == link.adults)
        and (link.children is None or o.children == link.children)
    )


async def find_offer(session: AsyncSession, link: OfferLink) -> tuple[Offer | None, str | None]:
    """The imported offer this link points at: (offer, "exact" | "same_trip" | "same_hotel")."""
    base = select(Offer).where(Offer.provider == link.provider.value)

    if link.external_id:
        rows = (await session.execute(base.where(Offer.external_id == link.external_id))).scalars().all()
        if rows:
            return sorted(rows, key=lambda o: _rank(o, link))[0], "exact"

    keys = link.url_key_variants() if link.provider.value == "rainbow" else []
    if keys:
        cond = or_(*(Offer.offer_url.contains(k) for k in keys))
        rows = (await session.execute(base.where(cond))).scalars().all()
        if rows:
            return sorted(rows, key=lambda o: _rank(o, link))[0], "exact"

    if link.external_id_prefix and link.departure_date:
        rows = (
            await session.execute(base.where(Offer.external_id.startswith(link.external_id_prefix)))
        ).scalars().all()
        rows = [o for o in rows if _fits_trip(o, link)]
        if rows:
            return sorted(rows, key=lambda o: _rank(o, link))[0], "same_trip"

    hotel_conds = []
    if link.hotel_code:
        hotel_conds.append(Offer.hotel_code == link.hotel_code)
        if link.provider.value == "wakacje_pl":
            hotel_conds.append(Offer.external_id.startswith(f"wak:{link.hotel_code}:"))
    if fragment := link.hotel_url_fragment():
        hotel_conds.append(Offer.offer_url.contains(fragment))
    if not hotel_conds:
        return None, None
    stmt = base.where(or_(*hotel_conds))
    if link.departure_date:
        stmt = stmt.where(Offer.departure_date == link.departure_date)
        if link.nights:
            stmt = stmt.where(Offer.duration_nights == link.nights)
        rows = (await session.execute(stmt)).scalars().all()
        rows = [o for o in rows if _fits_trip(o, link)]
        if rows:
            return sorted(rows, key=lambda o: _rank(o, link))[0], "same_trip"
        return None, None
    # link to a hotel (or a Rainbow trip we haven't imported): cheapest upcoming departure
    today = datetime.now(UTC).date()
    rows = (
        await session.execute(
            stmt.where(Offer.is_available.is_(True), Offer.departure_date > today)
            .order_by(Offer.price_per_person)
            .limit(50)
        )
    ).scalars().all()
    if rows:
        return sorted(rows, key=lambda o: _rank(o, link))[0], "same_hotel"
    return None, None


# --- price points -----------------------------------------------------------------------------


def record_price(
    watch: LinkWatch,
    price_pp: Decimal | None,
    price_total: Decimal | None,
    available: bool,
    source: str,
    now: datetime,
) -> bool:
    """Append a price point when something changed (or once a day). Returns True if added."""
    watch.last_checked_at = now
    last = watch.prices[-1] if watch.prices else None
    if price_pp is None:
        if last is not None and last.available and not available:
            watch.prices.append(
                LinkWatchPrice(price_per_person=last.price_per_person, price_total=last.price_total,
                               available=False, source=source, checked_at=now)
            )
            return True
        return False
    changed = (
        last is None
        or last.price_per_person != price_pp
        or last.available != available
        or now - last.checked_at >= SAME_PRICE_POINT_EVERY
    )
    if available:
        watch.last_price_per_person = price_pp
        watch.last_price_total = price_total
        if watch.first_price_per_person is None:
            watch.first_price_per_person = price_pp
        if watch.min_price_per_person is None or price_pp < watch.min_price_per_person:
            watch.min_price_per_person = price_pp
    if changed:
        watch.prices.append(
            LinkWatchPrice(price_per_person=price_pp, price_total=price_total, available=available,
                           source=source, checked_at=now)
        )
    return changed


def _copy_trip(watch: LinkWatch, src) -> None:
    watch.title = src.title or watch.title
    watch.hotel_name = src.hotel_name or watch.hotel_name
    watch.country = src.country or watch.country
    watch.departure_date = src.departure_date
    watch.nights = src.duration_nights
    watch.departure_city = src.departure_city
    watch.adults = src.adults
    watch.children = src.children


async def _attach_offer(session: AsyncSession, watch: LinkWatch, offer: Offer, kind: str, now: datetime) -> None:
    from app.services.watchlist_service import add_to_watchlist

    watch.offer_id = offer.id
    watch.offer = offer
    watch.match_kind = kind
    watch.status = "hotel" if kind == "same_hotel" else ("matched" if offer.is_available else "gone")
    watch.last_error = None
    _copy_trip(watch, offer)
    if kind != "same_hotel":
        await add_to_watchlist(session, owner_chat_id(), offer.id, current_price=offer.price_per_person,
                               current_deal_score=offer.deal_score)
    record_price(watch, offer.price_per_person, offer.price_total, offer.is_available, "import", now)


def _apply_page(watch: LinkWatch, result: PageResult, now: datetime) -> None:
    if result.offer is not None:
        o = result.offer
        _copy_trip(watch, o)
        watch.match_kind = "page"
        watch.status = "matched"
        watch.last_error = None
        record_price(watch, o.price_per_person, o.price_total, True, "page", now)
        return
    if result.title and not watch.title:
        watch.title = result.title[:500]
    if result.available is False:
        watch.status = "gone"
        watch.last_error = result.reason
        record_price(watch, None, None, False, "page", now)
        return
    if result.price_hint is not None:
        watch.status = "pending"
        watch.last_error = " ".join(result.notes) or None
        record_price(watch, result.price_hint, None, True, "page", now)
        watch.match_kind = "page_hint"
        return
    watch.status = "pending" if watch.status != "gone" else watch.status
    watch.last_checked_at = now
    watch.last_error = (result.reason or "Nie udało się odczytać oferty.")[:500]


# --- public API -------------------------------------------------------------------------------


async def add_link(
    session: AsyncSession,
    text: str,
    *,
    read_page: PageReader | None = read_offer_page,
    target_pp: Decimal | None = None,
    now: datetime | None = None,
) -> tuple[LinkWatch, bool]:
    """Start watching a pasted link. Returns (watch, created). Raises LinkError for bad links."""
    now = now or datetime.now(UTC)
    link = parse_offer_link(text)
    key = link_key(link)
    watch = (await session.execute(select(LinkWatch).where(LinkWatch.link_key == key))).scalar_one_or_none()
    created = watch is None
    if watch is None:
        watch = LinkWatch(
            url=link.url, link_key=key, provider=link.provider.value, parsed=link.describe(),
            status="pending", departure_date=link.departure_date, nights=link.nights,
            departure_city=link.airport, adults=link.adults, children=link.children, prices=[],
            active=True,
            # readable name until the agency confirms the real one
            hotel_name=link.hotel_slug.replace("-", " ").title()[:500] if link.hotel_slug else None,
        )
        session.add(watch)
    else:
        watch.active = True
    if target_pp is not None:
        watch.target_price_per_person = target_pp
    await check_link(session, watch, read_page=read_page, now=now, force_page=True)
    await session.flush()
    return watch, created


async def check_link(
    session: AsyncSession,
    watch: LinkWatch,
    *,
    read_page: PageReader | None = read_offer_page,
    sender: Sender | None = None,
    now: datetime | None = None,
    force_page: bool = False,
) -> None:
    """Refresh one watch: from its imported offer when we have one, else from the page."""
    now = now or datetime.now(UTC)
    link = parse_offer_link(watch.url)
    offer = watch.offer
    hotel_watch = watch.match_kind == "same_hotel"
    if offer is None or not offer.is_available or hotel_watch:
        # a hotel link follows the hotel's cheapest departure, which can be another row each time
        prev = watch.last_price_per_person if hotel_watch else None
        found, kind = await find_offer(session, link)
        if found is not None and (found.is_available or offer is None):
            await _attach_offer(session, watch, found, kind, now)
            await _after_import_price(session, watch, prev, sender)
            return
    if offer is not None and offer.is_available:
        _copy_trip(watch, offer)
        watch.status = "hotel" if watch.match_kind == "same_hotel" else "matched"
        record_price(watch, offer.price_per_person, offer.price_total, True, "import", now)
        await _target_alert(watch, sender)
        return
    if read_page is None:
        return
    due = force_page or watch.last_checked_at is None or now - watch.last_checked_at >= PAGE_CHECK_EVERY
    if not due:
        return
    # only a trusted page reading is a baseline (a JSON-LD hint may be a total for everyone)
    before = watch.last_price_per_person if watch.match_kind == "page" else None
    result = await read_page(link)
    _apply_page(watch, result, now)
    if offer is not None and watch.status == "gone":
        # the imported row is gone and the page agrees
        watch.last_error = watch.last_error or "Biuro nie ma już tej oferty."
    if result.offer is not None:
        # here the imported row (if any) is gone, so the page is the only price source
        await _page_alert(session, watch, before, sender)


async def _after_import_price(
    session: AsyncSession, watch: LinkWatch, prev: Decimal | None, sender: Sender | None
) -> None:
    """Alerts after a price from our own data: hotel links get drop + target alerts here
    (the watchlist doesn't cover them), exact/same-trip matches only the target alert."""
    if watch.match_kind == "same_hotel":
        await _page_alert(session, watch, prev, sender, source="import")
    else:
        await _target_alert(watch, sender)


async def _target_alert(watch: LinkWatch, sender: Sender | None) -> None:
    """Imported matches: the watchlist alerts on drops; this adds "your target price is reached"
    once per new low at or under the target (last_notified_price remembers it)."""
    price, target = watch.last_price_per_person, watch.target_price_per_person
    if price is None or target is None or price > target:
        return
    if watch.last_notified_price is not None and price >= watch.last_notified_price:
        return
    if sender is None:
        from app.deals.alerts import _default_sender

        sender = _default_sender
    name = html_lib.escape(watch.hotel_name or watch.title or "Obserwowana oferta")
    text = (
        f"🎯 <b>{name}</b>\n"
        f"Cena <b>{int(price)} zł/os.</b> jest już na Twoim celu ({int(target)} zł/os.)\n"
        f"Wylot {watch.departure_date or '?'}, {watch.nights or '?'} nocy, {html_lib.escape(watch.departure_city or '?')}\n"
        f"<a href=\"{html_lib.escape(watch.url)}\">Otwórz ofertę</a>"
    )
    try:
        if await sender(text, None):
            watch.last_notified_price = price
    except Exception:
        logger.exception("linkwatch: target alert failed for %s", watch.id)


async def _page_alert(
    session: AsyncSession, watch: LinkWatch, before: Decimal | None, sender: Sender | None, source: str = "page"
) -> None:
    """Telegram for page-only watches (matched ones alert through the watchlist)."""
    from app.services.app_settings_service import load_alert_settings

    price = watch.last_price_per_person
    ref = watch.last_notified_price or before
    if price is None or ref is None or price >= ref:
        if watch.last_notified_price is None and price is not None:
            watch.last_notified_price = price
        return
    drop = ref - price
    cfg = await load_alert_settings(session)
    hit_target = watch.target_price_per_person is not None and price <= watch.target_price_per_person
    if not hit_target and (drop < Decimal(str(cfg.watch_min_drop_pln)) or drop / ref * 100 < Decimal(str(cfg.watch_min_drop_pct))):
        return
    if sender is None:
        from app.deals.alerts import _default_sender

        sender = _default_sender
    name = html_lib.escape(watch.hotel_name or watch.title or "Obserwowana oferta")
    text = (
        f"📉 <b>{name}</b>\n"
        f"Cena spadła z {int(ref)} do <b>{int(price)} zł/os.</b> (−{int(drop)} zł)\n"
        f"Wylot {watch.departure_date or '?'}, {watch.nights or '?'} nocy, {html_lib.escape(watch.departure_city or '?')}\n"
        f"{'Odczytane ze strony biura' if source == 'page' else 'Najtańszy termin w hotelu'}. <a href=\"{html_lib.escape(watch.url)}\">Otwórz ofertę</a>"
    )
    try:
        if await sender(text, None):
            watch.last_notified_price = price
    except Exception:
        logger.exception("linkwatch: alert failed for %s", watch.id)


async def resolve_after_import(
    session: AsyncSession, provider: str, now: datetime | None = None, sender: Sender | None = None
) -> int:
    """Match pending links of this provider against what the import just saved."""
    now = now or datetime.now(UTC)
    rows = (
        await session.execute(
            select(LinkWatch).where(
                LinkWatch.active.is_(True),
                LinkWatch.provider == provider,
                or_(
                    LinkWatch.offer_id.is_(None),
                    LinkWatch.status.in_(("gone", "hotel")),
                    LinkWatch.target_price_per_person.is_not(None),
                ),
            )
        )
    ).scalars().all()
    matched = 0
    for w in rows:
        try:
            link = parse_offer_link(w.url)
        except ValueError:
            continue
        prev = w.last_price_per_person if w.match_kind == "same_hotel" else None
        found, kind = await find_offer(session, link)
        if found is not None and found.is_available and (
            w.offer_id != found.id or w.status == "gone" or kind == "same_hotel"
        ):
            await _attach_offer(session, w, found, kind, now)
            await _after_import_price(session, w, prev, sender)
            matched += 1
        elif w.offer is not None and w.offer.is_available:
            record_price(w, w.offer.price_per_person, w.offer.price_total, True, "import", now)
            await _after_import_price(session, w, prev, sender)
    return matched


async def check_all(
    session: AsyncSession,
    *,
    read_page: PageReader | None = read_offer_page,
    sender: Sender | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    # never-checked and longest-unchecked first, so the page-read cap can't starve later watches
    rows = (
        (
            await session.execute(
                select(LinkWatch)
                .where(LinkWatch.active.is_(True))
                .order_by(LinkWatch.last_checked_at.asc().nulls_first(), LinkWatch.id)
            )
        )
        .scalars()
        .all()
    )
    pages = 0
    for w in rows:
        # only a link to one trip expires; a hotel link moves on to the next cheapest departure
        trip_date = (w.parsed or {}).get("departure_date")
        if trip_date and date.fromisoformat(trip_date) < now.date():
            w.status, w.active = "gone", False
            continue
        page_due = w.offer is None or not w.offer.is_available
        reader = read_page if (page_due and pages < MAX_PAGE_READS_PER_RUN) else None
        if reader is not None and w.last_checked_at and now - w.last_checked_at < PAGE_CHECK_EVERY:
            reader = None
        try:
            await check_link(session, w, read_page=reader, sender=sender, now=now)
        except Exception:
            logger.exception("linkwatch: check failed for %s", w.id)
        if reader is not None:
            pages += 1
    return {"watches": len(rows), "page_reads": pages}
