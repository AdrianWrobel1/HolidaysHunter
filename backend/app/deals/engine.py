"""Deal Score: how good is this price compared with what similar offers cost?

Everything here is deterministic and uses only data we actually imported:

1. Market: the median price per person per night (PPN) of comparable offers.
   Comparable = same country (and region when it has enough offers), same
   transport, same board, same travellers, hotel standard within half a star, stay length
   within a few nights, departure within a few weeks. The offer itself and
   other departures of the same hotel on the same day are excluded so one
   hotel cannot set its own benchmark.
2. History: the offer's own recorded prices (drops, lowest-ever).

Score 0-100, 50 = typical price. Each 1% below the market median adds 1.5
points; history adds up to +/-12. With few comparables the score is pulled
towards 50 and confidence is lowered; with fewer than MIN_COMPARABLES there
is no score at all (we say so rather than guess).
"""

from __future__ import annotations

import bisect
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MIN_COMPARABLES = 4  # below this: no score
FULL_CONFIDENCE_COMPARABLES = 15  # at or above this: score not shrunk
REGION_MIN_COMPARABLES = 8  # use region-level market when it has this many
DURATION_WINDOW_NIGHTS = 3
DATE_WINDOW_DAYS = 21
STARS_WINDOW = 0.5
MARKET_POINTS_PER_PCT = 1.5
HISTORY_MAX_POINTS = 12.0

LABEL_GREAT = "Super okazja"
LABEL_GOOD = "Dobra cena"
LABEL_TYPICAL = "Cena typowa"
LABEL_EXPENSIVE = "Drożej niż zwykle"
LABEL_UNKNOWN = "Za mało danych"


@dataclass(frozen=True)
class PricePoint:
    price_per_person: float
    recorded_at: datetime


@dataclass
class OfferSnapshot:
    """The fields the engine needs. Built from an Offer row or a test fixture."""

    key: str  # unique per offer (the DB id as string)
    provider: str
    hotel_name: str
    country: str
    region: str | None
    meal_type: str
    adults: int
    children: int
    hotel_stars: float | None
    duration_nights: int
    departure_date: date
    price_per_person: float
    history: list[PricePoint] = field(default_factory=list)
    transport_type: str = "flight"

    @property
    def ppn(self) -> float:
        return self.price_per_person / max(1, self.duration_nights)

    @property
    def hotel_key(self) -> str:
        return " ".join(self.hotel_name.lower().split())


@dataclass
class DealResult:
    score: int | None
    label: str
    confidence: str  # "high" | "medium" | "low" | "none"
    discount_pct: float | None  # + = cheaper than market median
    market_ppn: float | None
    offer_ppn: float
    comparables: int
    market_scope: str | None  # "region" | "country"
    history: dict
    reasons: list[str]

    def to_json(self) -> dict:
        return {
            "score": self.score,
            "label": self.label,
            "confidence": self.confidence,
            "discount_pct": self.discount_pct,
            "market_ppn": self.market_ppn,
            "offer_ppn": round(self.offer_ppn, 2),
            "comparables": self.comparables,
            "market_scope": self.market_scope,
            "history": self.history,
            "reasons": self.reasons,
        }


def label_for(score: int | None) -> str:
    if score is None:
        return LABEL_UNKNOWN
    if score >= 80:
        return LABEL_GREAT
    if score >= 62:
        return LABEL_GOOD
    if score >= 42:
        return LABEL_TYPICAL
    return LABEL_EXPENSIVE


def _fmt_day(iso_day: str) -> str:
    """"2026-08-15" -> "15.08.2026"."""
    try:
        return date.fromisoformat(iso_day).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return str(iso_day)


def _fmt_pln(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " zł"


def analyze_history(snapshot: OfferSnapshot, now: datetime | None = None) -> dict:
    """Facts from the offer's own price history (per person prices)."""
    points = sorted(snapshot.history, key=lambda p: p.recorded_at)
    current = snapshot.price_per_person
    if not points:
        return {"points": 0, "current": current}
    prices = [p.price_per_person for p in points]
    first = prices[0]
    low = min(prices)
    high = max(prices)
    result: dict = {
        "points": len(points),
        "current": current,
        "first": first,
        "min": low,
        "max": high,
        "median": statistics.median(prices),
        "tracked_since": points[0].recorded_at.date().isoformat(),
        "change_since_first_pct": round((first - current) / first * 100, 1) if first > 0 else 0.0,
        "is_lowest": len(set(prices)) > 1 and current <= low,
    }
    if len(points) >= 2:
        previous = prices[-2]
        result["previous"] = previous
        result["last_change_pct"] = (
            round((previous - current) / previous * 100, 1) if previous > 0 else 0.0
        )
    now = now or points[-1].recorded_at
    week_ago = now - timedelta(days=7)
    before_week = [p.price_per_person for p in points if p.recorded_at <= week_ago]
    if before_week:
        ref = before_week[-1]
        result["change_7d_pct"] = round((ref - current) / ref * 100, 1) if ref > 0 else 0.0
    return result


def _history_points(history: dict) -> float:
    """+ for an offer that got cheaper than it used to be, - for one that got pricier."""
    if history.get("points", 0) < 2 or not history.get("median"):
        return 0.0
    vs_median_pct = (history["median"] - history["current"]) / history["median"] * 100
    pts = max(-HISTORY_MAX_POINTS, min(HISTORY_MAX_POINTS, vs_median_pct * 0.8))
    if history.get("is_lowest"):
        pts = min(HISTORY_MAX_POINTS, pts + 3)
    return pts


class MarketIndex:
    """Comparable-offer lookup over a batch of offers (usually one country)."""

    def __init__(self, offers: Iterable[OfferSnapshot]) -> None:
        self._groups: dict[tuple, list[OfferSnapshot]] = defaultdict(list)
        for o in offers:
            self._groups[self._group_key(o)].append(o)
        self._dates: dict[tuple, list[date]] = {}
        for key, items in self._groups.items():
            items.sort(key=lambda o: o.departure_date)
            self._dates[key] = [o.departure_date for o in items]

    @staticmethod
    def _group_key(o: OfferSnapshot) -> tuple:
        # flight packages and self-transport/bus trips are different markets
        return (o.country, o.transport_type, o.meal_type, o.adults, o.children)

    def comparables(self, target: OfferSnapshot) -> tuple[list[OfferSnapshot], str | None]:
        key = self._group_key(target)
        items = self._groups.get(key, [])
        dates = self._dates.get(key, [])
        lo = bisect.bisect_left(dates, target.departure_date - timedelta(days=DATE_WINDOW_DAYS))
        hi = bisect.bisect_right(dates, target.departure_date + timedelta(days=DATE_WINDOW_DAYS))
        matches: list[OfferSnapshot] = []
        for other in items[lo:hi]:
            if other.key == target.key:
                continue
            if other.hotel_key == target.hotel_key and other.departure_date == target.departure_date:
                continue  # same hotel, same day (other airport/provider) is not the market
            if abs(other.duration_nights - target.duration_nights) > DURATION_WINDOW_NIGHTS:
                continue
            if (target.hotel_stars is None) != (other.hotel_stars is None):
                continue
            if (
                target.hotel_stars is not None
                and abs(float(other.hotel_stars) - float(target.hotel_stars)) > STARS_WINDOW
            ):
                continue
            matches.append(other)
        if target.region:
            same_region = [o for o in matches if o.region == target.region]
            if len(same_region) >= REGION_MIN_COMPARABLES:
                return same_region, "region"
        return matches, "country"

    def score(self, target: OfferSnapshot, now: datetime | None = None) -> DealResult:
        comps, scope = self.comparables(target)
        return score_offer(target, comps, scope, now=now)


def score_offer(
    target: OfferSnapshot,
    comparables: Sequence[OfferSnapshot],
    scope: str | None,
    now: datetime | None = None,
) -> DealResult:
    history = analyze_history(target, now=now)
    reasons: list[str] = []
    n = len(comparables)

    if n < MIN_COMPARABLES or target.price_per_person <= 0:
        if n < MIN_COMPARABLES:
            reasons.append(
                f"Za mało podobnych ofert do porównania ({n}), więc nie oceniamy ceny."
            )
        return DealResult(
            score=None,
            label=LABEL_UNKNOWN,
            confidence="none",
            discount_pct=None,
            market_ppn=None,
            offer_ppn=target.ppn,
            comparables=n,
            market_scope=scope,
            history=history,
            reasons=reasons + _history_reasons(history),
        )

    market_ppn = statistics.median(o.ppn for o in comparables)
    discount = (market_ppn - target.ppn) / market_ppn * 100 if market_ppn > 0 else 0.0

    raw = 50.0 + discount * MARKET_POINTS_PER_PCT + _history_points(history)
    weight = min(1.0, n / FULL_CONFIDENCE_COMPARABLES)
    shrunk = 50.0 + (raw - 50.0) * (0.5 + 0.5 * weight)
    score = int(round(max(0.0, min(100.0, shrunk))))

    if n >= FULL_CONFIDENCE_COMPARABLES and scope == "region":
        confidence = "high"
    elif n >= FULL_CONFIDENCE_COMPARABLES or (n >= 8 and scope == "region"):
        confidence = "medium"
    else:
        confidence = "low"

    where = target.region if scope == "region" and target.region else target.country
    market_total = market_ppn * target.duration_nights
    if discount >= 1:
        reasons.append(
            f"Taniej o {discount:.0f}% niż mediana {n} podobnych ofert ({where}), "
            f"czyli ok. {_fmt_pln(market_total - target.price_per_person)} mniej na osobę."
        )
    elif discount <= -1:
        reasons.append(
            f"Drożej o {abs(discount):.0f}% niż mediana {n} podobnych ofert ({where})."
        )
    else:
        reasons.append(f"Cena na poziomie mediany {n} podobnych ofert ({where}).")
    reasons.extend(_history_reasons(history))

    return DealResult(
        score=score,
        label=label_for(score),
        confidence=confidence,
        discount_pct=round(discount, 1),
        market_ppn=round(market_ppn, 2),
        offer_ppn=target.ppn,
        comparables=n,
        market_scope=scope,
        history=history,
        reasons=reasons,
    )


def _history_reasons(history: dict) -> list[str]:
    out: list[str] = []
    if history.get("points", 0) < 2:
        return out
    if history.get("is_lowest"):
        out.append(
            f"Najniższa cena tej oferty od {_fmt_day(history['tracked_since'])} "
            f"(wcześniej do {_fmt_pln(history['max'])}/os.)."
        )
    change_7d = history.get("change_7d_pct")
    if change_7d is not None and abs(change_7d) >= 2:
        if change_7d > 0:
            out.append(f"W ostatnim tygodniu potaniała o {change_7d:.0f}%.")
        else:
            out.append(f"W ostatnim tygodniu podrożała o {abs(change_7d):.0f}%.")
    return out
