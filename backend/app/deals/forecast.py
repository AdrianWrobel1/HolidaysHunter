"""Buy now or wait? An empirical 7-day outcome model plus an expected-cost-of-waiting rule.

For every tracked variant we know its price at any moment between first and last sighting
(prices are a step function) and whether it disappeared. That gives labelled samples:

    at time t, lead time L = departure - t, horizon h = min(7, L - 1) days
    outcome = "gone"  if the variant disappeared in (t, t + h] (before departure)
              "drop"  if price(t + h) <= price(t) * (1 - 3%)
              "rise"  if price(t + h) >= price(t) * (1 + 3%)
              "flat"  otherwise
    samples whose horizon is not observed yet are right-censored and skipped.

Samples are taken once a day per variant and each variant gets total weight 1 per stratum,
so a variant tracked for 80 days does not count 80 times (overlapping windows are
autocorrelated). Strata = lead-time bucket x high season (calendar_pl.is_high_season).

Probabilities are Dirichlet-multinomial posterior means with an informative prior taken
from published Polish data (Wakacje Maciek Studio monitoring 2026, Traveldata 2023-2026):

    P(k | stratum) = (n_k + a * prior_k) / (n + a),     a = PRIOR_STRENGTH

Decision (expected cost of waiting a week, per person, in zł):

    ECW = P(rise) * E[rise] - P(drop) * E[drop] + P(gone) * L_gone
    L_gone = max(switch_floor * price, typical_price - price)   (replacement is the market)

    ECW >  +tau -> "buy_now";  ECW < -tau -> "wait";  else "no_signal"    (tau = 1% of price)
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from app.deals import stats
from app.deals.calendar_pl import is_high_season

OUTCOMES = ("drop", "flat", "rise", "gone")
CHANGE_THRESHOLD = 0.03
HORIZON_DAYS = 7
PRIOR_STRENGTH = 20.0
SWITCH_FLOOR = 0.02
DECISION_TAU = 0.01

# (label, lower bound exclusive, upper bound inclusive) in days to departure
LEAD_BUCKETS: list[tuple[str, int, int]] = [
    ("0-7", -1, 7),
    ("8-14", 7, 14),
    ("15-30", 14, 30),
    ("31-60", 30, 60),
    ("61-90", 60, 90),
    ("91+", 90, 10_000),
]

# Weekly priors. "drop" off-season = share of offers >3% cheaper a week later
# (Wakacje Maciek Studio, 40k offers, Sep-Dec 2026; 0-7 extrapolated from daily rates).
# High-season priors reflect Traveldata 2024-2026: in the summer peak prices mostly rose.
# "rise" and "gone" are our assumptions until our own data overrides them.
_PRIOR_OFF = {
    "0-7": (0.45, 0.25, 0.15, 0.15),
    "8-14": (0.39, 0.36, 0.15, 0.10),
    "15-30": (0.29, 0.49, 0.15, 0.07),
    "31-60": (0.20, 0.60, 0.15, 0.05),
    "61-90": (0.14, 0.70, 0.12, 0.04),
    "91+": (0.08, 0.81, 0.08, 0.03),
}
_PRIOR_HIGH = {
    "0-7": (0.18, 0.40, 0.22, 0.20),
    "8-14": (0.15, 0.46, 0.25, 0.14),
    "15-30": (0.12, 0.53, 0.25, 0.10),
    "31-60": (0.10, 0.60, 0.22, 0.08),
    "61-90": (0.08, 0.68, 0.18, 0.06),
    "91+": (0.06, 0.78, 0.12, 0.04),
}
PRIOR_MAGNITUDE = {"drop": 0.06, "rise": 0.05}  # median relative size of a >3% move
MAGNITUDE_SHRINK_K = 10.0


def lead_bucket(lead_days: int) -> str:
    for label, lo, hi in LEAD_BUCKETS:
        if lo < lead_days <= hi:
            return label
    return LEAD_BUCKETS[-1][0]


def prior(bucket: str, high_season: bool) -> dict[str, float]:
    values = (_PRIOR_HIGH if high_season else _PRIOR_OFF)[bucket]
    return dict(zip(OUTCOMES, values, strict=True))


@dataclass
class TrackedVariant:
    key: str
    departure_date: date
    first_seen_at: datetime
    last_seen_at: datetime
    is_available: bool
    prices: list[tuple[datetime, float]]  # change points, ascending
    # first import that did NOT see it (Offer.unavailable_since); None = unknown (old rows)
    gone_observed_at: datetime | None = None


@dataclass
class Sample:
    key: str
    t: datetime
    lead_days: int
    high_season: bool
    outcome: str
    change: float  # relative price change over the horizon (0 for gone)
    price: float


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def label_samples(
    variants: Iterable[TrackedVariant],
    *,
    as_of: datetime | None = None,
    threshold: float = CHANGE_THRESHOLD,
) -> list[Sample]:
    """Daily labelled samples whose horizon ends before `as_of` (no look-ahead)."""
    out: list[Sample] = []
    for v in variants:
        first, last = _aware(v.first_seen_at), _aware(v.last_seen_at)
        prices = [(_aware(t), p) for t, p in v.prices]
        if not prices:
            continue
        times = [t for t, _ in prices]

        def value_at(moment: datetime, prices=prices, times=times) -> float:
            i = bisect.bisect_right(times, moment)
            return prices[i - 1][1] if i else prices[0][1]  # first row may lag first_seen by ms

        dep = datetime.combine(v.departure_date, time(12), tzinfo=UTC)
        observed_until = min(last, as_of) if as_of else last
        # disappearance is dated by the import that first missed it, and only counts once
        # that import happened before as_of (no look-ahead)
        gone_at = None
        if not v.is_available and last < dep - timedelta(days=1):
            gone_at = _aware(v.gone_observed_at) if v.gone_observed_at else last
            if as_of and gone_at > as_of:
                gone_at = None
        t = first
        while t < dep:
            if gone_at is not None and t > last:
                break  # not observed after the last sighting
            lead = (v.departure_date - t.date()).days
            if lead < 1:
                break
            h = timedelta(days=min(HORIZON_DAYS, max(1, lead - 1)))
            end = t + h
            p0 = value_at(t)
            if p0 is None or p0 <= 0:
                t += timedelta(days=1)
                continue
            high = is_high_season(v.departure_date)
            if gone_at is not None and t <= last and t <= gone_at <= end:
                # every observed anchor whose horizon reaches the disappearance counts
                # (they may fall in different lead-time strata; fit() reweights per variant)
                out.append(Sample(v.key, t, lead, high, "gone", 0.0, p0))
                t += timedelta(days=1)
                continue
            if end > observed_until:
                if gone_at is not None and t <= last:
                    # this window ends between the last sighting and the observed
                    # disappearance: unresolved, but a later anchor may still reach it
                    t += timedelta(days=1)
                    continue
                break  # censored
            p1 = value_at(end)
            change = (p1 - p0) / p0
            outcome = "drop" if change <= -threshold else "rise" if change >= threshold else "flat"
            out.append(Sample(v.key, t, lead, high, outcome, change, p0))
            t += timedelta(days=1)
    return out


@dataclass
class Stratum:
    counts: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    n: float = 0.0
    drop_sizes: list[tuple[float, float]] = field(default_factory=list)  # (size, weight)
    rise_sizes: list[tuple[float, float]] = field(default_factory=list)


class EmpiricalForecaster:
    def __init__(self, prior_strength: float = PRIOR_STRENGTH) -> None:
        self.prior_strength = prior_strength
        self.strata: dict[tuple[str, bool], Stratum] = defaultdict(Stratum)
        self.samples = 0

    def fit(self, samples: Sequence[Sample]) -> EmpiricalForecaster:
        per_variant: dict[tuple[str, str, bool], int] = defaultdict(int)
        for s in samples:
            per_variant[(s.key, lead_bucket(s.lead_days), s.high_season)] += 1
        for s in samples:
            b = lead_bucket(s.lead_days)
            w = 1.0 / per_variant[(s.key, b, s.high_season)]
            st = self.strata[(b, s.high_season)]
            st.counts[s.outcome] += w
            st.n += w
            if s.outcome == "drop":
                st.drop_sizes.append((-s.change, w))
            elif s.outcome == "rise":
                st.rise_sizes.append((s.change, w))
        self.samples = len(samples)
        return self

    def _magnitude(self, sizes: list[tuple[float, float]], kind: str) -> float:
        base = PRIOR_MAGNITUDE[kind]
        if not sizes:
            return base
        med = stats.weighted_quantile([s for s, _ in sizes], [w for _, w in sizes], 0.5)
        n = sum(w for _, w in sizes)
        return stats.shrink(med, n, MAGNITUDE_SHRINK_K, towards=base)

    def predict(self, lead_days: int, departure_date: date) -> dict:
        b = lead_bucket(lead_days)
        high = is_high_season(departure_date)
        st = self.strata.get((b, high)) or Stratum()
        probs = stats.dirichlet_posterior(dict(st.counts), prior(b, high), self.prior_strength)
        n_eff = st.n
        return {
            "horizon_days": min(HORIZON_DAYS, max(1, lead_days - 1)),
            "lead_bucket": b,
            "high_season": high,
            "p": {k: round(v, 3) for k, v in probs.items()},
            "expected_drop_pct": round(self._magnitude(st.drop_sizes, "drop") * 100, 1),
            "expected_rise_pct": round(self._magnitude(st.rise_sizes, "rise") * 100, 1),
            "n_eff": round(n_eff, 1),
            "data_weight": round(n_eff / (n_eff + self.prior_strength), 2),
            "confidence": "high" if n_eff >= 100 else "medium" if n_eff >= 20 else "low",
        }


def recommend(forecast: dict, price: float, typical_price: float | None) -> dict:
    """Expected cost of waiting (per person) and the buy/wait recommendation."""
    p = forecast["p"]
    drop = forecast["expected_drop_pct"] / 100 * price
    rise = forecast["expected_rise_pct"] / 100 * price
    loss_gone = max(SWITCH_FLOOR * price, (typical_price - price) if typical_price else 0.0)
    ecw = p["rise"] * rise - p["drop"] * drop + p["gone"] * loss_gone
    tau = DECISION_TAU * price
    if ecw > tau:
        action, label = "buy_now", "Kupuj teraz"
        why = "Bardziej prawdopodobny wzrost ceny lub zniknięcie oferty niż spadek."
    elif ecw < -tau:
        action, label = "wait", "Możesz poczekać"
        why = "Historycznie takie oferty częściej tanieją w ciągu tygodnia."
    else:
        action, label = "no_signal", "Brak wyraźnego sygnału"
        why = "Szanse spadku i wzrostu są podobne."
    return {
        "action": action,
        "label": label,
        "why": why,
        "expected_cost_of_waiting_pp": round(ecw),
        "expected_saving_if_drop_pp": round(drop),
        "loss_if_gone_pp": round(loss_gone),
    }


def forecast_offer(
    model: EmpiricalForecaster,
    *,
    departure_date: date,
    price: float,
    typical_price: float | None,
    now: datetime | None = None,
) -> dict | None:
    now = now or datetime.now(UTC)
    lead = (departure_date - now.date()).days
    if lead < 1 or price <= 0:
        return None
    f = model.predict(lead, departure_date)
    f["recommendation"] = recommend(f, price, typical_price)
    return f
