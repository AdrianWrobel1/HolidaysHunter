"""Sanity checks an offer must pass before we tell the user about it.

Old alerts were often wrong because they were sent straight from whatever
the scraper returned. Now every alert candidate goes through these checks;
an offer that fails is simply not announced (and gets re-checked on the
next import, so a real deal is only delayed, never lost).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.deals.refresh import max_alert_age

MIN_PPN = 40.0  # zł per person per night; below this it's a parsing error
MAX_PPN = 5000.0
MAX_STALE_HOURS = 36  # absolute limit; the real limit depends on lead time (refresh.py)
SUSPICIOUS_DROP_PCT = 45.0  # bigger single drop must be seen twice before alerting
CONFIRMATION_GAP = timedelta(minutes=10)


@dataclass
class ValidationResult:
    ok: bool
    problems: list[str]
    needs_confirmation: bool = False


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def validate_offer(offer: Any, now: datetime | None = None, today: date | None = None) -> ValidationResult:
    """Check one Offer row. Returns ok=False with Polish reasons when it fails."""
    now = now or datetime.now(UTC)
    today = today or now.date()
    problems: list[str] = []

    if not getattr(offer, "is_available", False):
        problems.append("oferta niedostępna")
    if not getattr(offer, "offer_url", None):
        problems.append("brak linku do oferty")

    dep = getattr(offer, "departure_date", None)
    ret = getattr(offer, "return_date", None)
    nights = int(getattr(offer, "duration_nights", 0) or 0)
    if dep is None or dep <= today:
        problems.append("termin wylotu minął")
    if nights <= 0 or nights > 30:
        problems.append(f"podejrzana długość pobytu ({nights} nocy)")
    elif dep is not None and ret is not None and abs((ret - dep).days - nights) > 1:
        problems.append("daty nie zgadzają się z liczbą nocy")

    ppp = float(getattr(offer, "price_per_person", 0) or 0)
    total = float(getattr(offer, "price_total", 0) or 0)
    adults = int(getattr(offer, "adults", 0) or 0)
    children = int(getattr(offer, "children", 0) or 0)
    if ppp <= 0:
        problems.append("brak ceny")
    elif nights > 0:
        ppn = ppp / nights
        if ppn < MIN_PPN:
            problems.append(f"cena nierealnie niska ({ppn:.0f} zł/os./noc)")
        elif ppn > MAX_PPN:
            problems.append(f"cena nierealnie wysoka ({ppn:.0f} zł/os./noc)")
    if ppp > 0 and total > 0 and children == 0 and adults > 0:
        expected = ppp * adults
        if abs(total - expected) / expected > 0.05:
            problems.append("cena łączna nie zgadza się z ceną za osobę")

    last_seen = _aware(getattr(offer, "last_seen_at", None))
    max_age = (
        max_alert_age(dep, today) if dep is not None and dep > today else timedelta(hours=MAX_STALE_HOURS)
    )
    if last_seen is None or now - last_seen > timedelta(hours=MAX_STALE_HOURS):
        problems.append("oferta dawno nie potwierdzona przez import")
    elif now - last_seen > max_age:
        hours = int(max_age.total_seconds() // 3600)
        problems.append(f"cena nie potwierdzona w ostatnich {hours} h (przy tak bliskim wylocie to za długo)")

    needs_confirmation = False
    history = sorted(getattr(offer, "price_history", None) or [], key=lambda h: _aware(h.recorded_at))
    flags = set(((getattr(offer, "deal_details", None) or {}).get("flags")) or [])
    if len(history) >= 2:
        prev = float(history[-2].price_per_person)
        cur = float(history[-1].price_per_person)
        changed_at = _aware(history[-1].recorded_at)
        unconfirmed = last_seen is None or changed_at is None or last_seen - changed_at < CONFIRMATION_GAP
        if prev > 0 and (prev - cur) / prev * 100 >= SUSPICIOUS_DROP_PCT and unconfirmed:
            needs_confirmation = True
            problems.append(
                f"spadek o {(prev - cur) / prev * 100:.0f}% w jednym imporcie, "
                "czekamy na potwierdzenie w kolejnym"
            )
        elif "outlier_low" in flags and cur < prev and unconfirmed:
            # robust outlier vs the market (modified z <= -3.5): re-read before announcing
            needs_confirmation = True
            problems.append("cena odstaje od rynku, czekamy na potwierdzenie w kolejnym imporcie")
    elif "outlier_low" in flags and len(history) == 1:
        first_seen = _aware(getattr(offer, "first_seen_at", None))
        if last_seen is None or first_seen is None or last_seen - first_seen < CONFIRMATION_GAP:
            needs_confirmation = True
            problems.append("nowa oferta z ceną odstającą od rynku, czekamy na potwierdzenie")

    return ValidationResult(ok=not problems, problems=problems, needs_confirmation=needs_confirmation)


# Problems that make an offer's price unusable as a market benchmark. Missing link
# or an unconfirmed drop make it unfit for an alert, but its price is still real.
_MARKET_BREAKING = (
    "podejrzana długość",
    "daty nie zgadzają",
    "brak ceny",
    "nierealnie",
    "cena łączna",
    "dawno nie potwierdzona",
    "oferta niedostępna",
)


def is_market_sane(offer: Any, now: datetime | None = None) -> bool:
    """Can this offer's price be used as a benchmark for other offers?"""
    res = validate_offer(offer, now=now, today=date.min)
    return not any(m in p for p in res.problems for m in _MARKET_BREAKING)
