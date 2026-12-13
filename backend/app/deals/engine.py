"""Deal Score v2: how attractive is this price? (0-100, 50 = typical)

The score answers one question only: *is the current price unusually good for what it is?*
Whether to buy now or wait is a different question (forecast.py), and so is the risk of
the offer selling out. Mixing them (e.g. points for days-to-departure, as some competitors
do) would punish genuine last-minute deals.

Components, each c in [-1, 1] (+1 = very cheap).

Core (weighted mean, weights 25 / 10):
    market      seasonally adjusted comparables. Statistical signal (mid-rank percentile
                + robust z from MAD) AND economic size of the discount must agree:
                c = sign * min(|c_stat|, |c_econ|), c_econ = tanh(discount / 25%)
    history     current price vs the variant's own time-weighted 30/90-day average
Adjustments (points, at most +-5 each):
    near_min    distance to the variant's 90-day minimum (CamelCamelCamel 5% rule)
    fresh_drop  size of the latest *real* drop (EU Omnibus rule: vs 30-day minimum
                before the reduction); a fake promo (drop that only undoes a recent
                hike) gets -0.5
    quality     guest rating vs comparables at a similar price

    raw   = 50 + 50 * sum(w_i c_i) / sum(w_i over available core) + sum(5 * c_adj)
    score = 50 + (raw - 50) * (0.5 + 0.5 * min(1, n / 15))     n = comparables

A missing core component is left out of the weighted mean, so a brand-new offer is not
penalised for having no history. With fewer than MIN_COMPARABLES comparables there is
no score at all. Full derivation and references: docs/deal-model.md.
"""

from __future__ import annotations

import bisect
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from app.deals import stats
from app.deals.calendar_pl import classify
from app.deals.seasonality import PRIOR_FACTORS, SeasonFactors

MODEL_VERSION = "v2"

MIN_COMPARABLES = 4  # below this: no score
FULL_CONFIDENCE_COMPARABLES = 15  # at or above this: score not shrunk
REGION_MIN_COMPARABLES = 8  # use region-level market when it has this many
DURATION_WINDOW_NIGHTS = 3
DATE_WINDOW_DAYS = 21
STARS_WINDOW = 0.5

CORE_WEIGHTS = {"market": 25.0, "history": 10.0}
ADJUST_POINTS = {"near_min": 5.0, "fresh_drop": 5.0, "quality": 5.0}
ECON_SCALE_PCT = 25.0  # tanh(discount / 25%): 10% -> 0.38, 20% -> 0.66, 30% -> 0.83
HISTORY_SCALE = 0.10  # 10% below own average -> c = tanh(1) = 0.76
NEAR_MIN_BAND = 0.05  # within 5% of the 90-day minimum counts as "near the low"
FRESH_DROP_HOURS = 72
FRESH_DROP_FULL_PCT = 10.0
FAKE_PROMO_MIN_CLAIMED_PCT = 3.0
FAKE_PROMO_MAX_REAL_PCT = 0.5
MIN_HISTORY_DAYS = 3.0
QUALITY_SCALE = 1.0  # 1 rating point (0-10) above comparables -> tanh(1)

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
    """The fields the engine needs. Built from an Offer row or a test fixture.

    `history` must already be limited to the current product segment (variant.py)."""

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
    hotel_rating: float | None = None
    product_changed: bool = False
    # "" = default listing; family prices only compare with the same party (app.core.party)
    party_key: str = ""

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
    market: dict = field(default_factory=dict)
    components: dict = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)
    season: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {
            "model_version": MODEL_VERSION,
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
            "market": self.market,
            "components": self.components,
            "flags": self.flags,
            "season": self.season,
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


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


# --- own history --------------------------------------------------------------------


def _real_drop(points: list[tuple[datetime, float]], idx: int) -> float | None:
    """Omnibus-style drop of change point `idx`: vs the lowest price in the 30 days before it."""
    t, price = points[idx]
    before = [(pt, pv) for pt, pv in points[:idx]]
    if not before:
        return None
    # the price in force at t-30d plus every change in (t-30d, t)
    start = t - timedelta(days=30)
    in_window = [pv for pt, pv in before if pt > start]
    at_start = stats.step_value_at(before, start)
    if at_start is not None:
        in_window.append(at_start)
    elif not in_window:
        in_window = [before[-1][1]]
    ref = min(in_window)
    return (ref - price) / ref * 100 if ref > 0 else None


def analyze_history(snapshot: OfferSnapshot, now: datetime | None = None) -> dict:
    """Facts from the variant's own price history (per person prices, current segment)."""
    points = sorted(
        ((_aware(p.recorded_at), float(p.price_per_person)) for p in snapshot.history),
        key=lambda p: p[0],
    )
    current = snapshot.price_per_person
    if not points:
        return {"points": 0, "current": current}
    now = _aware(now) if now else points[-1][0]
    prices = [p for _, p in points]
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
        "tracked_since": points[0][0].date().isoformat(),
        "tracked_days": round(max(0.0, (now - points[0][0]).total_seconds()) / 86400, 1),
        "change_since_first_pct": round((first - current) / first * 100, 1) if first > 0 else 0.0,
        "is_lowest": len(set(prices)) > 1 and current <= low,
    }
    if len(points) >= 2:
        previous = prices[-2]
        result["previous"] = previous
        result["last_change_pct"] = (
            round((previous - current) / previous * 100, 1) if previous > 0 else 0.0
        )
        result["last_change_at"] = points[-1][0].isoformat()
    ref7 = stats.step_value_at(points, now - timedelta(days=7))
    if ref7:
        result["change_7d_pct"] = round((ref7 - current) / ref7 * 100, 1)

    for days in (7, 30, 90):
        tw = stats.time_weighted_stats(points, now - timedelta(days=days), now)
        if tw:
            result[f"twap_{days}d"] = round(tw["mean"], 2)
            result[f"min_{days}d"] = tw["min"]
            result[f"max_{days}d"] = tw["max"]
            result[f"observed_{days}d"] = tw["observed_days"]
            if days == 90 and len(set(tw["values"])) > 1:
                # time-weighted percentile of the current price within its own 90 days
                below = sum(w for v, w in zip(tw["values"], tw["weights"], strict=True) if v < current)
                equal = sum(w for v, w in zip(tw["values"], tw["weights"], strict=True) if v == current)
                result["percentile_90d"] = round((below + 0.5 * equal) / sum(tw["weights"]), 3)

    # latest drop and whether it is real (EU Omnibus: vs lowest price in prior 30 days)
    for i in range(len(points) - 1, 0, -1):
        if points[i][1] < points[i - 1][1]:
            claimed = (points[i - 1][1] - points[i][1]) / points[i - 1][1] * 100
            real = _real_drop(points, i)
            result["last_drop"] = {
                "at": points[i][0].isoformat(),
                "claimed_pct": round(claimed, 1),
                "real_pct": round(real, 1) if real is not None else None,
                "hours_ago": round((now - points[i][0]).total_seconds() / 3600, 1),
                "is_current": i == len(points) - 1,
            }
            result["fake_promo"] = bool(
                i == len(points) - 1
                and claimed >= FAKE_PROMO_MIN_CLAIMED_PCT
                and real is not None
                and real <= FAKE_PROMO_MAX_REAL_PCT
            )
            break
    return result


def _history_components(history: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    current = history.get("current") or 0
    if current <= 0 or history.get("points", 0) < 1:
        return out
    observed = history.get("observed_90d") or 0
    ref = history.get("twap_30d") if (history.get("observed_30d") or 0) >= MIN_HISTORY_DAYS else None
    if ref is None and observed >= MIN_HISTORY_DAYS:
        ref = history.get("twap_90d")
    if ref and history.get("points", 0) >= 2:
        out["history"] = math.tanh(((ref - current) / ref) / HISTORY_SCALE)
    low = history.get("min_90d")
    if low and observed >= 7 and history.get("points", 0) >= 2:
        if current <= low:
            out["near_min"] = 1.0
        else:
            out["near_min"] = _clip(1 - (current / low - 1) / NEAR_MIN_BAND, 0.0, 1.0)
    drop = history.get("last_drop")
    if drop and drop.get("is_current") and drop["hours_ago"] <= FRESH_DROP_HOURS:
        if history.get("fake_promo"):
            out["fresh_drop"] = -0.5
        elif drop.get("real_pct") is not None and drop["real_pct"] > 0:
            out["fresh_drop"] = _clip(drop["real_pct"] / FRESH_DROP_FULL_PCT, 0.0, 1.0)
    return out


# --- market ---------------------------------------------------------------------------


class MarketIndex:
    """Comparable-offer lookup over a batch of offers (usually one country)."""

    def __init__(self, offers: Iterable[OfferSnapshot], factors: SeasonFactors | None = None) -> None:
        self.factors = factors or PRIOR_FACTORS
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
        # children's ages change the price a lot, so a family price only meets prices
        # for the same party (party_key), never 2-adult prices
        return (o.country, o.transport_type, o.meal_type, o.adults, o.children, o.party_key)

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
        return score_offer(target, comps, scope, now=now, factors=self.factors)


def _adjusted_ppns(
    target: OfferSnapshot, comparables: Sequence[OfferSnapshot], factors: SeasonFactors
) -> list[float]:
    t_season = classify(target.departure_date).season
    return [o.ppn * factors.ratio(t_season, classify(o.departure_date).season) for o in comparables]


def _market_component(x: float, values: list[float]) -> tuple[float, dict]:
    pct = stats.midrank_percentile(x, values)
    z = stats.robust_z(x, values)
    mz = stats.modified_z(x, values)
    c_pct = 1 - 2 * pct if pct is not None else 0.0
    c_z = -math.tanh(z / 2) if z is not None else c_pct
    c_stat = 0.5 * (c_pct + c_z)
    med = stats.median(values)
    discount = (med - x) / med * 100 if med > 0 else 0.0
    c_econ = math.tanh(discount / ECON_SCALE_PCT)
    # statistical AND practical significance: both must point the same way
    c = math.copysign(min(abs(c_stat), abs(c_econ)), c_econ) if c_stat * c_econ > 0 else 0.0
    ci = stats.median_ci(values, 0.90)
    info = {
        "percentile": round(pct, 3) if pct is not None else None,
        "robust_z": round(z, 2) if z is not None else None,
        "modified_z": round(mz, 2) if mz is not None else None,
        "median_ci90": [round(ci[0], 2), round(ci[1], 2)] if ci else None,
        "robust_sigma_pct": (
            round(stats.robust_scale(values) / med * 100, 1) if med > 0 else None
        ),
        "c_stat": round(c_stat, 3),
        "c_econ": round(c_econ, 3),
    }
    return c, info


def _quality_component(target: OfferSnapshot, comparables: Sequence[OfferSnapshot]) -> float | None:
    if target.hotel_rating is None:
        return None
    # comparables in the same price band (+-15% PPN) - "what else does this money buy?"
    band = [
        float(o.hotel_rating)
        for o in comparables
        if o.hotel_rating is not None and abs(o.ppn - target.ppn) <= 0.15 * target.ppn
    ]
    if len(band) < 3:
        return None
    return math.tanh((float(target.hotel_rating) - stats.median(band)) / QUALITY_SCALE)


def score_offer(
    target: OfferSnapshot,
    comparables: Sequence[OfferSnapshot],
    scope: str | None,
    now: datetime | None = None,
    factors: SeasonFactors | None = None,
) -> DealResult:
    factors = factors or PRIOR_FACTORS
    history = analyze_history(target, now=now)
    reasons: list[str] = []
    flags: list[str] = []
    n = len(comparables)
    day = classify(target.departure_date)
    season = {"class": day.season, "ferie_share": day.ferie_share, "peak": day.peak}

    if target.product_changed:
        flags.append("product_changed")
    if history.get("fake_promo"):
        flags.append("fake_promo")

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
            flags=flags,
            season=season,
        )

    adjusted = _adjusted_ppns(target, comparables, factors)
    market_ppn = stats.median(adjusted)
    discount = (market_ppn - target.ppn) / market_ppn * 100 if market_ppn > 0 else 0.0
    c_market, market = _market_component(target.ppn, adjusted)
    market["seasonally_adjusted"] = any(
        abs(a - o.ppn) > 1e-9 for a, o in zip(adjusted, comparables, strict=True)
    )
    if market.get("modified_z") is not None and market["modified_z"] <= -stats.OUTLIER_Z:
        flags.append("outlier_low")  # needs confirmation before any alert

    comps = {"market": c_market, **_history_components(history)}
    q = _quality_component(target, comparables)
    if q is not None:
        comps["quality"] = q
    core = {k: c for k, c in comps.items() if k in CORE_WEIGHTS}
    wsum = sum(CORE_WEIGHTS[k] for k in core)
    core_points = {k: 50.0 * CORE_WEIGHTS[k] * c / wsum for k, c in core.items()}
    adj_points = {k: ADJUST_POINTS[k] * c for k, c in comps.items() if k in ADJUST_POINTS}
    raw = 50.0 + sum(core_points.values()) + sum(adj_points.values())
    weight = min(1.0, n / FULL_CONFIDENCE_COMPARABLES)
    shrink = 0.5 + 0.5 * weight
    score = int(round(_clip(50.0 + (raw - 50.0) * shrink, 0.0, 100.0)))
    components = {
        k: {"c": round(c, 3), "points": round({**core_points, **adj_points}[k] * shrink, 1)}
        for k, c in comps.items()
    }

    ci = market.get("median_ci90")
    rel_ci = (ci[1] - ci[0]) / market_ppn if ci and market_ppn > 0 else None
    if n >= FULL_CONFIDENCE_COMPARABLES and scope == "region" and (rel_ci is None or rel_ci <= 0.30):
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
        if ci and target.ppn < ci[0]:
            reasons.append("To istotnie poniżej typowej ceny (poza 90% przedziałem ufności mediany).")
    elif discount <= -1:
        reasons.append(
            f"Drożej o {abs(discount):.0f}% niż mediana {n} podobnych ofert ({where})."
        )
    else:
        reasons.append(f"Cena na poziomie mediany {n} podobnych ofert ({where}).")
    if market["seasonally_adjusted"]:
        reasons.append("Ceny podobnych ofert z innych terminów przeliczone na sezon tego wyjazdu.")
    reasons.extend(_history_reasons(history))
    if "outlier_low" in flags:
        reasons.append("Cena odstaje od rynku tak mocno, że potwierdzimy ją przed alertem.")
    if "product_changed" in flags:
        reasons.append("Biuro zmieniło szczegóły tej oferty (lot/pokój/daty), historia liczona od zmiany.")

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
        market=market,
        components=components,
        flags=flags,
        season=season,
    )


def _history_reasons(history: dict) -> list[str]:
    out: list[str] = []
    if history.get("points", 0) < 2:
        return out
    if history.get("fake_promo"):
        drop = history.get("last_drop") or {}
        out.append(
            f"Uwaga: „obniżka” o {drop.get('claimed_pct', 0):.0f}% tylko cofa niedawną podwyżkę "
            "(cena nie jest niższa niż w ostatnich 30 dniach)."
        )
    elif history.get("is_lowest"):
        out.append(
            f"Najniższa cena tej oferty od {_fmt_day(history['tracked_since'])} "
            f"(wcześniej do {_fmt_pln(history['max'])}/os.)."
        )
    change_7d = history.get("change_7d_pct")
    if change_7d is not None and abs(change_7d) >= 2 and not history.get("fake_promo"):
        if change_7d > 0:
            out.append(f"W ostatnim tygodniu potaniała o {change_7d:.0f}%.")
        else:
            out.append(f"W ostatnim tygodniu podrożała o {abs(change_7d):.0f}%.")
    return out
