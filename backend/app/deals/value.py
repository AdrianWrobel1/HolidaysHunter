"""What the offer card shows: value vs the usual price, one line of proof, warnings.

Value comes from the deal engine (median price of similar offers, see engine.py),
turned into the two numbers a person reads: "−37% / 680 zł taniej niż zwykle".
The proof line says where the "usual" price comes from and, when the offer's own
history supports it, that this is its lowest price in the last 90 days.
Nothing is estimated here: without a market median there is no value.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

LOW_WINDOW_DAYS = 90
LOW_RATING = 7.0  # 0-10 scale
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6  # exclusive: 05:59 is still night


def _pln(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " zł"


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def lowest_in_window(history: list[Any], current: float, now: datetime) -> int | None:
    """Days for which the current price is the lowest we've seen (capped at 90), else None.

    Price rows are written only when the price changes, so the price in force at the
    window start is the last row before it.
    """
    points = sorted(
        ((_aware(h.recorded_at), float(h.price_per_person)) for h in history if h.recorded_at),
        key=lambda p: p[0],
    )
    if len(points) < 2:
        return None
    cutoff = now - timedelta(days=LOW_WINDOW_DAYS)
    before = [p for p in points if p[0] < cutoff]
    window = ([before[-1]] if before else []) + [p for p in points if p[0] >= cutoff]
    prices = [p for _, p in window]
    if len(set(prices)) < 2 or current > min(prices) + 0.5:
        return None
    span = (now - (cutoff if before else window[0][0])).days
    return max(1, min(LOW_WINDOW_DAYS, span))


def offer_value(offer: Any, now: datetime | None = None, history: list[Any] | None = None) -> dict | None:
    """{pct, amount_pp, usual_pp, comparables, confidence, lowest_days, proof} or None."""
    details = getattr(offer, "deal_details", None) or {}
    pct = details.get("discount_pct")
    market_ppn = details.get("market_ppn")
    nights = int(getattr(offer, "duration_nights", 0) or 0)
    price = float(getattr(offer, "price_per_person", 0) or 0)
    if pct is None or not market_ppn or nights <= 0 or price <= 0:
        return None
    now = now or datetime.now(UTC)
    usual = float(market_ppn) * nights
    comparables = int(details.get("comparables") or 0)
    lowest_days = lowest_in_window(history or [], price, now) if history is not None else None

    proof = [f"Zwykle {_pln(usual)}"]
    if lowest_days is not None:
        proof.append(
            "najniżej w 90 dni" if lowest_days >= LOW_WINDOW_DAYS else f"najniżej, odkąd śledzimy ({lowest_days} dni)"
        )
    else:
        proof.append(f"mediana {comparables} podobnych ofert")

    return {
        "pct": round(float(pct), 1),
        "amount_pp": round(usual - price),
        "usual_pp": round(usual),
        "comparables": comparables,
        "confidence": details.get("confidence") or "low",
        "lowest_days": lowest_days,
        "proof": " · ".join(proof),
    }


# Usable holiday hours per day: 08:00-22:00. Day 1 starts ~6 h after take-off (flight +
# transfer + check-in); the last day ends ~3 h before the return flight.
DAY_START, DAY_END = 8, 22
ARRIVAL_LAG_H, RETURN_LEAD_H = 6, 3
LATE_OUTBOUND_HOUR = 15
EARLY_RETURN_HOUR = 10


def _hour(hhmm: str | None) -> float | None:
    if not hhmm or ":" not in hhmm:
        return None
    try:
        h, m = hhmm.split(":", 1)
        return int(h) + int(m[:2]) / 60
    except ValueError:
        return None


def flight_quality(offer: Any) -> dict | None:
    """Effective holiday days given flight times: {effective_days, lost_days, per_day_pp}."""
    nights = int(getattr(offer, "duration_nights", 0) or 0)
    out_h = _hour(getattr(offer, "outbound_time", None))
    ret_h = _hour(getattr(offer, "return_time", None))
    if nights <= 0 or (out_h is None and ret_h is None):
        return None
    span = DAY_END - DAY_START
    first = 0.7 if out_h is None else max(0.0, min(1.0, (DAY_END - (out_h + ARRIVAL_LAG_H)) / span))
    last = 0.5 if ret_h is None else max(0.0, min(1.0, ((ret_h - RETURN_LEAD_H) - DAY_START) / span))
    effective = (nights - 1) + first + last
    price = float(getattr(offer, "price_per_person", 0) or 0)
    return {
        "effective_days": round(effective, 1),
        "lost_days": round(nights + 1 - effective, 1),
        "per_day_pp": round(price / effective) if effective > 0 and price > 0 else None,
    }


def _night(hhmm: str | None) -> bool:
    if not hhmm or ":" not in hhmm:
        return False
    try:
        hour = int(hhmm.split(":", 1)[0])
    except ValueError:
        return False
    return hour >= NIGHT_START_HOUR or hour < NIGHT_END_HOUR


def offer_warnings(offer: Any) -> list[dict]:
    """Small, factual warnings for the card: [{code, label}]. Airport is checked in the app
    (it depends on where the user flies from)."""
    out: list[dict] = []
    out_time = getattr(offer, "outbound_time", None)
    ret_time = getattr(offer, "return_time", None)
    if _night(out_time):
        out.append({"code": "night_flight", "label": f"Nocny wylot ({out_time})"})
    if _night(ret_time):
        out.append({"code": "night_return", "label": f"Nocny powrót ({ret_time})"})
    out_h, ret_h = _hour(out_time), _hour(ret_time)
    if out_h is not None and not _night(out_time) and out_h >= LATE_OUTBOUND_HOUR:
        out.append({"code": "late_outbound", "label": f"Późny wylot ({out_time}) – 1. dzień w podróży"})
    if ret_h is not None and not _night(ret_time) and ret_h < EARLY_RETURN_HOUR:
        out.append({"code": "early_return", "label": f"Wczesny powrót ({ret_time}) – ostatni dzień stracony"})

    meal = getattr(offer, "meal_type", None)
    if meal == "self_catering":
        out.append({"code": "no_board", "label": "Bez wyżywienia"})
    elif meal == "bed_and_breakfast":
        out.append({"code": "no_board", "label": "Tylko śniadania (BB)"})
    elif meal == "unknown":
        out.append({"code": "board_unknown", "label": "Biuro nie podało wyżywienia"})

    rating = getattr(offer, "hotel_rating", None)
    if rating is not None and float(rating) < LOW_RATING:
        out.append(
            {"code": "low_rating", "label": f"Niska ocena gości ({float(rating):.1f}/10)".replace(".", ",")}
        )

    details = getattr(offer, "deal_details", None) or {}
    if "fake_promo" in (details.get("flags") or []):
        out.append({"code": "fake_promo", "label": "Pozorna obniżka: cena wraca do poziomu sprzed podwyżki"})
    if "product_changed" in (details.get("flags") or []):
        out.append({"code": "product_changed", "label": "Biuro zmieniło szczegóły oferty (lot/pokój/daty)"})
    if details.get("discount_pct") is not None and details.get("confidence") == "low":
        out.append(
            {
                "code": "few_comparables",
                "label": f"Mało podobnych ofert do porównania ({details.get('comparables', 0)})",
            }
        )
    return out
