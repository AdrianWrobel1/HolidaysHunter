"""Flight deal detection: is this fare cheaper than the typical fare on the route?

Typical fare = median of the lowest daily prices observed for the same route
(origin city -> destination city), the same trip type (one way, or round trip
of a similar length) and departures in the same month, over the last
``flights_history_days`` days. Robust statistics on purpose: the median and
the interquartile range ignore one-off spikes and error fares.

    discount  = 1 - price / median
    robust z  = (median - price) / (IQR / 1.349)
    score     = 50 + 1.2 * discount%    (50 = typical, clipped to 0..100)

Tiers follow the price-dynamics research in project memory (<5% normal,
5-10 good, 10-20 deal, 20-30 very good, 30-40 super, >40 exceptional). A tier
of "Okazja" or higher also needs z >= 1, i.e. the fare must stand out from the
normal spread on that route; otherwise it is lowered one tier.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

MIN_SAMPLE = 8

TIERS: list[tuple[float, str]] = [
    (40, "Wyjątkowa okazja"),
    (30, "Super okazja"),
    (20, "Bardzo dobra okazja"),
    (10, "Okazja"),
    (5, "Dobra cena"),
    (-5, "Zwykła cena"),
    (-1000, "Drożej niż zwykle"),
]


def trip_bucket(trip_days: int) -> int:
    """0 one way, 1 weekend (1-4), 2 week (5-9), 3 two weeks (10-16), 4 longer."""
    if trip_days <= 0:
        return 0
    if trip_days <= 4:
        return 1
    if trip_days <= 9:
        return 2
    if trip_days <= 16:
        return 3
    return 4


BUCKET_LABELS = {
    0: "w jedną stronę",
    1: "weekend",
    2: "ok. tygodnia",
    3: "ok. 2 tygodni",
    4: "dłuższy pobyt",
}


@dataclass
class RouteStats:
    sample_size: int
    median: float
    p25: float
    p75: float
    minimum: float
    source: str = (
        "history"  # "history" (stored observations) or "calendar" (current month calendar)
    )


@dataclass
class FlightDeal:
    score: int | None
    label: str
    discount_pct: float | None = None
    typical_price: float | None = None
    lowest_seen: float | None = None
    sample_size: int = 0
    confidence: str | None = None
    z: float | None = None
    is_lowest: bool = False
    drop_pct: float | None = None
    stats_source: str | None = None
    reasons: list[str] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "label": self.label,
            "discount_pct": self.discount_pct,
            "typical_price": self.typical_price,
            "lowest_seen": self.lowest_seen,
            "sample_size": self.sample_size,
            "confidence": self.confidence,
            "z": self.z,
            "is_lowest": self.is_lowest,
            "drop_pct": self.drop_pct,
            "stats_source": self.stats_source,
            "reasons": self.reasons,
            "warnings": self.warnings,
        }


def percentile(sorted_values: list[float], q: float) -> float:
    """Linear-interpolated percentile (same as PostgreSQL percentile_cont)."""
    if not sorted_values:
        raise ValueError("empty")
    pos = (len(sorted_values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def stats_from_prices(prices: list[float], source: str = "calendar") -> RouteStats | None:
    values = sorted(float(p) for p in prices if p and p > 0)
    if len(values) < MIN_SAMPLE:
        return None
    return RouteStats(
        sample_size=len(values),
        median=percentile(values, 0.5),
        p25=percentile(values, 0.25),
        p75=percentile(values, 0.75),
        minimum=values[0],
        source=source,
    )


def _tier(discount_pct: float) -> int:
    for i, (threshold, _) in enumerate(TIERS):
        if discount_pct >= threshold:
            return i
    return len(TIERS) - 1


def fare_warnings(
    departure_at: datetime | None,
    return_at: datetime | None,
    transfers: int,
    return_transfers: int | None = None,
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if departure_at is not None and departure_at.hour < 6:
        out.append({"code": "night_out", "label": f"Nocny wylot ({departure_at:%H:%M})"})
    if return_at is not None and return_at.hour < 6:
        out.append({"code": "night_back", "label": f"Nocny powrót ({return_at:%H:%M})"})
    if transfers > 0 or (return_transfers or 0) > 0:
        n = max(transfers, return_transfers or 0)
        out.append({"code": "transfers", "label": "Przesiadka" if n == 1 else f"{n} przesiadki"})
    return out


def evaluate(
    price: Decimal | float,
    stats: RouteStats | None,
    previous_price: Decimal | float | None = None,
    warnings: list[dict[str, str]] | None = None,
) -> FlightDeal:
    price_f = float(price)
    warnings = list(warnings or [])
    drop = None
    if previous_price:
        prev = float(previous_price)
        if prev > 0:
            drop = round((prev - price_f) / prev * 100, 1)

    if stats is None or stats.sample_size < MIN_SAMPLE or stats.median <= 0:
        deal = FlightDeal(
            score=None,
            label="Za mało danych",
            sample_size=stats.sample_size if stats else 0,
            drop_pct=drop,
            warnings=warnings,
            reasons=[
                "Za mało cen na tej trasie, żeby ocenić okazję. Historia zbiera się z każdym pobraniem."
            ],
        )
        return deal

    discount = (stats.median - price_f) / stats.median * 100
    spread = (stats.p75 - stats.p25) / 1.349
    z = (stats.median - price_f) / spread if spread > 0 else (3.0 if discount > 0 else 0.0)
    tier = _tier(discount)
    reasons = [
        f"Zwykle ok. {stats.median:.0f} zł (mediana z {stats.sample_size} cen"
        + (", ostatnie miesiące)" if stats.source == "history" else ", ten miesiąc)"),
    ]
    okazja_idx = next(i for i, (_, label) in enumerate(TIERS) if label == "Okazja")
    if tier <= okazja_idx and z < 1.0:
        tier += 1
        reasons.append("Ceny na tej trasie mocno się wahają, więc ocena jest ostrożniejsza.")
    label = TIERS[tier][1]
    is_lowest = price_f <= stats.minimum
    if discount > 0:
        reasons.insert(0, f"{discount:.0f}% taniej niż zwykle")
    if is_lowest:
        reasons.append("Najniższa cena, jaką widzieliśmy na tej trasie")
    if drop is not None and drop >= 3:
        reasons.append(f"Spadek o {drop:.0f}% od poprzedniego sprawdzenia")
    if discount >= 70:
        warnings.append(
            {
                "code": "too_cheap",
                "label": "Wyjątkowo tanio: promocja albo błąd taryfy, sprawdź szybko, zanim zniknie",
            }
        )

    n = stats.sample_size
    confidence = "niska" if n < 15 else "średnia" if n < 40 else "wysoka"
    return FlightDeal(
        score=max(0, min(100, round(50 + discount * 1.2))),
        label=label,
        discount_pct=round(discount, 1),
        typical_price=round(stats.median, 0),
        lowest_seen=round(min(stats.minimum, price_f), 0),
        sample_size=n,
        confidence=confidence,
        z=round(z, 2),
        is_lowest=is_lowest,
        drop_pct=drop,
        stats_source=stats.source,
        reasons=reasons,
        warnings=warnings,
    )
