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
    if details.get("discount_pct") is not None and details.get("confidence") == "low":
        out.append(
            {
                "code": "few_comparables",
                "label": f"Mało podobnych ofert do porównania ({details.get('comparables', 0)})",
            }
        )
    return out
