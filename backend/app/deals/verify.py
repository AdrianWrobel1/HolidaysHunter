"""Re-check an offer's price at the source before we vouch for it.

The biggest complaint about deal sites is "the price was different at the agency".
So before an alert, and whenever the user asks ("Sprawdź cenę teraz"), the offer is
checked again and gets one of four statuses:

    confirmed     the agency shows the same price and conditions
    changed       the agency shows a different price and/or conditions
                  (the row is updated, so the app shows the new data)
    gone          the agency still sells the hotel, but not this date/airport/board
    unverifiable  we could not tell (agency did not answer, or the hotel is not on
                  its result list this time)

How the check is done: the agency's search listing for the offer's country is read
again with the same provider + normalizer the import uses (one request per
provider x country, however many offers are checked) and the offer is looked up by
its provider identity. An offer confirmed by an import moments ago (FRESH) is not
fetched again: that import *was* the check.

Limits, stated plainly: this is the price from the agency's search results. The
price on the agency's booking page can still differ (e.g. extra fees added at
booking), and reading single offer pages is not implemented for every agency yet.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.deals.conditions import describe_change

logger = logging.getLogger(__name__)

FRESH = timedelta(minutes=15)
PRICE_TOLERANCE_PLN = Decimal("1")
PRICE_TOLERANCE_PCT = Decimal("0.5")

STATUS_LABELS = {
    "confirmed": "Cena potwierdzona",
    "changed": "Cena lub warunki się zmieniły",
    "gone": "Oferta zniknęła u biura",
    "unverifiable": "Nie udało się sprawdzić",
}

PROVIDER_NAMES = {"itaka": "ITAKA", "tui": "TUI", "rainbow": "Rainbow", "wakacje_pl": "Wakacje.pl", "exim": "Exim Tours", "grecos": "Grecos", "anex": "Anex Tour"}

# (provider, country) -> normalized offers from a fresh read, or None when the read failed
Fetcher = Callable[[str, str], Awaitable[list[Any] | None]]


@dataclass
class PriceCheck:
    status: str
    checked_at: datetime
    source: str  # "import" (seen by an import moments ago) | "recheck" (read again now)
    old_price: float | None = None
    new_price: float | None = None
    changes: list[dict] = field(default_factory=list)
    note: str = ""

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]

    def as_details(self) -> dict:
        d = asdict(self)
        d["checked_at"] = self.checked_at.isoformat()
        d["label"] = self.label
        return d


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def price_same(old: Decimal, new: Decimal) -> bool:
    diff = abs(Decimal(new) - Decimal(old))
    if diff <= PRICE_TOLERANCE_PLN:
        return True
    return old > 0 and diff / Decimal(old) * 100 <= PRICE_TOLERANCE_PCT


async def fetch_listing(provider: str, country: str) -> list[Any] | None:
    """Read the agency's listing for one country again; None if the read failed."""
    from app.models.enums import Provider
    from app.providers.registry import get_provider_entry

    entry = get_provider_entry(Provider(provider))
    importer = entry.create_provider()
    normalizer = entry.create_normalizer()
    try:
        raw = await importer.fetch_offers(filter_params={"country": [country]})
    except Exception as exc:  # network, parsing: we simply could not check
        logger.warning("Price check: reading %s/%s failed: %s", provider, country, exc)
        return None
    finally:
        if hasattr(importer, "close"):
            try:
                await importer.close()
            except Exception:
                pass
    if not raw:
        return None
    out = []
    for item in raw:
        try:
            n = normalizer.normalize(item)
        except Exception:
            n = None
        if n is not None:
            out.append(n)
    return out or None


def _identity(o: Any) -> tuple:
    prov = getattr(o.provider, "value", o.provider)
    transport = getattr(o.transport_type, "value", o.transport_type)
    return (prov, o.external_id, o.departure_date, o.departure_city, int(o.adults), int(o.children or 0), transport)


def _hotel(o: Any) -> tuple:
    return (o.hotel_code or " ".join((o.hotel_name or "").lower().split()), o.country)


def _store(offer: Any, check: PriceCheck) -> None:
    offer.price_check_status = check.status
    offer.price_checked_at = check.checked_at
    offer.price_check_details = check.as_details()


def fresh_check(offer: Any, now: datetime) -> PriceCheck | None:
    """'Confirmed' without a request when an import saw this exact price moments ago."""
    last_seen = _aware(getattr(offer, "last_seen_at", None))
    if not getattr(offer, "is_available", False) or last_seen is None or now - last_seen > FRESH:
        return None
    price = float(offer.price_per_person)
    return PriceCheck("confirmed", last_seen, "import", price, price)


async def verify_offers(
    session: AsyncSession,
    offers: Sequence[Any],
    *,
    fetch: Fetcher | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict[Any, PriceCheck]:
    """Check offers at their source, update the rows, return {offer.id: PriceCheck}.

    ``force`` re-reads even offers an import confirmed moments ago (the user's
    "Sprawdź cenę teraz").
    """
    from sqlalchemy import update

    from app.deals.variant import variant_key_for
    from app.models.offer_event import OfferEvent
    from app.models.watchlist import OfferWatchlist
    from app.services.import_service import (
        VARIANT_TAKEOVER_PROVIDERS,
        _mark_back_in_stock,
        _record_price_change,
        _update_offer,
    )

    now = now or datetime.now(UTC)
    fetch = fetch or fetch_listing
    results: dict[Any, PriceCheck] = {}
    to_read: dict[tuple[str, str], list[Any]] = defaultdict(list)
    unique: dict[Any, Any] = {}
    for o in offers:
        unique.setdefault(o.id, o)  # one offer may back several alerts; check it once
    for o in unique.values():
        quick = None if force else fresh_check(o, now)
        if quick is not None:
            results[o.id] = quick
            _store(o, quick)
        else:
            to_read[(o.provider, o.country)].append(o)

    for (provider, country), group in to_read.items():
        listing = await fetch(provider, country)
        if not listing:
            for o in group:
                check = PriceCheck(
                    "unverifiable", now, "recheck", float(o.price_per_person), None,
                    note=f"{PROVIDER_NAMES.get(provider, provider)} nie odpowiedziało albo nic nie pokazało.",
                )
                results[o.id] = check
                _store(o, check)
            continue
        by_identity = {_identity(n): n for n in listing}
        by_variant = {variant_key_for(n): n for n in listing}
        hotels = {_hotel(n) for n in listing}
        for o in group:
            n = by_identity.get(_identity(o))
            if n is None and o.provider in VARIANT_TAKEOVER_PROVIDERS and o.variant_key:
                n = by_variant.get(o.variant_key)
            old_price = Decimal(o.price_per_person)
            if n is None:
                if _hotel(o) in hotels:
                    check = PriceCheck(
                        "gone", now, "recheck", float(old_price), None,
                        note="Biuro nadal sprzedaje ten hotel, ale nie ten termin/lotnisko/wyżywienie.",
                    )
                    if o.is_available:
                        o.is_available = False
                        o.availability_status = "gone_variant"
                        o.unavailable_since = now
                        session.add(OfferEvent(offer_id=o.id, kind="gone", details={"status": "gone_variant", "by": "recheck"}))
                else:
                    check = PriceCheck(
                        "unverifiable", now, "recheck", float(old_price), None,
                        note="Hotelu nie było tym razem na liście wyników biura, więc nie wiemy, czy oferta jest aktualna.",
                    )
                results[o.id] = check
                _store(o, check)
                continue
            if not o.is_available:
                _mark_back_in_stock(session, o)
                # back again: a later disappearance must get its own plan B message
                await session.execute(
                    update(OfferWatchlist).where(OfferWatchlist.offer_id == o.id).values(plan_b_sent_at=None)
                )
            price_changed, product_change = _update_offer(o, n)
            o.last_seen_at = now
            if product_change:
                session.add(OfferEvent(offer_id=o.id, kind="product_change", details=product_change))
            if price_changed or product_change:
                _record_price_change(session, o)
            new_price = Decimal(o.price_per_person)
            changes = describe_change(product_change)
            same = price_same(old_price, new_price) and not changes
            note = ""
            if not price_same(old_price, new_price):
                diff = new_price - old_price
                note = f"{'Drożej' if diff > 0 else 'Taniej'} o {abs(diff):.0f} zł/os."
            check = PriceCheck(
                "confirmed" if same else "changed", now, "recheck",
                float(old_price), float(new_price), changes, note,
            )
            results[o.id] = check
            _store(o, check)
            session.add(OfferEvent(offer_id=o.id, kind="price_verified", details=check.as_details()))
    await session.flush()
    return results


def check_line(offer: Any, now: datetime) -> str | None:
    """'✅ Cena potwierdzona w ITAKA 3 min temu' for an alert or the offer card."""
    if offer.price_check_status != "confirmed" or offer.price_checked_at is None:
        return None
    minutes = max(0, int((now - _aware(offer.price_checked_at)).total_seconds() // 60))
    ago = "przed chwilą" if minutes < 1 else f"{minutes} min temu"
    return f"✅ Cena potwierdzona w {PROVIDER_NAMES.get(offer.provider, offer.provider)} {ago}"
