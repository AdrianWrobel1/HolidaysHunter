"""Small, dependency-free robust statistics used by the deal model (v2).

Everything is deterministic and documented in docs/deal-model.md. Formulas:

* mid-rank empirical percentile  F(x) = (#{x_i < x} + 0.5 * #{x_i = x}) / n
  (Hazen plotting position; unbiased for ties, never exactly 0 or 1 inside the sample)
* MAD = median(|x_i - median(x)|);  robust scale  s = 1.4826 * MAD
  (consistent estimator of sigma for normal data, Rousseeuw & Croux 1993)
* modified z  M_i = 0.6745 * (x_i - median) / MAD   (Iglewicz & Hoaglin 1993,
  |M| > 3.5 = outlier)
* distribution-free CI for the median from order statistics (binomial,
  Conover 1999, ch. 3.2)
* time-weighted average of a step function (price is constant between changes)
* Dirichlet-multinomial posterior mean (additive smoothing with an informative prior)
* Brier score and log loss for multi-class probabilistic forecasts
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import datetime, timedelta

MAD_TO_SIGMA = 1.4826
MODIFIED_Z_CONST = 0.6745
OUTLIER_Z = 3.5


def median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def mad(values: Sequence[float]) -> float:
    m = median(values)
    return median([abs(v - m) for v in values])


def robust_scale(values: Sequence[float]) -> float:
    """sigma estimate from MAD; falls back to mean absolute deviation when MAD is 0."""
    if len(values) < 2:
        return 0.0
    s = MAD_TO_SIGMA * mad(values)
    if s > 0:
        return s
    m = median(values)
    mean_abs = sum(abs(v - m) for v in values) / len(values)
    return 1.2533 * mean_abs  # sqrt(pi/2): mean-abs-deviation -> sigma for normal data


def robust_z(x: float, values: Sequence[float]) -> float | None:
    """(x - median) / robust sigma. Negative = cheaper than typical. None if no spread."""
    if len(values) < 2:
        return None
    s = robust_scale(values)
    if s <= 0:
        return None
    return (x - median(values)) / s


def modified_z(x: float, values: Sequence[float]) -> float | None:
    """Iglewicz-Hoaglin modified z-score. |M| > 3.5 flags an outlier."""
    if len(values) < 3:
        return None
    d = mad(values)
    if d <= 0:
        return None
    return MODIFIED_Z_CONST * (x - median(values)) / d


def midrank_percentile(x: float, values: Sequence[float]) -> float | None:
    """Share of values below x (ties count half), in [0, 1]."""
    n = len(values)
    if n == 0:
        return None
    below = sum(1 for v in values if v < x)
    equal = sum(1 for v in values if v == x)
    return (below + 0.5 * equal) / n


def weighted_quantile(values: Sequence[float], weights: Sequence[float], q: float) -> float | None:
    pairs = sorted((v, w) for v, w in zip(values, weights, strict=True) if w > 0)
    if not pairs:
        return None
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= q * total - 1e-12:
            return v
    return pairs[-1][0]


def median_ci(values: Sequence[float], level: float = 0.90) -> tuple[float, float] | None:
    """Distribution-free CI for the median: [x_(k), x_(n-k+1)] with Binomial(n, 1/2).

    Returns None for samples too small to reach the requested level (n < 5 at 90%).
    """
    xs = sorted(values)
    n = len(xs)
    best: int | None = None
    log_half_n = n * math.log(0.5)
    cdf = 0.0  # P(B <= k - 1), accumulated in one pass; pmf in log space (no overflow)
    for k in range(1, n // 2 + 1):
        i = k - 1
        cdf += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + log_half_n)
        # P(x_(k) <= median <= x_(n-k+1)) = 1 - 2 * P(B <= k - 1)
        if 1 - 2 * cdf >= level - 1e-12:
            best = k
        else:
            break
    if best is None:
        return None
    return xs[best - 1], xs[n - best]


# --- step functions (price history) -------------------------------------------------


def step_value_at(points: Sequence[tuple[datetime, float]], moment: datetime) -> float | None:
    """Value of a step function (sorted (t, v) change points) at `moment`."""
    value = None
    for t, v in points:
        if t <= moment:
            value = v
        else:
            break
    return value


def time_weighted_stats(
    points: Sequence[tuple[datetime, float]], start: datetime, end: datetime
) -> dict | None:
    """Time-weighted mean, min, max and the duration-weighted sample over [start, end].

    `points` are price change points sorted by time; the value holds until the next point.
    The part of the window before the first point is ignored (we did not observe it).
    """
    if end <= start or not points:
        return None
    segments: list[tuple[float, float]] = []  # (value, seconds)
    for i, (t, v) in enumerate(points):
        seg_start = max(t, start)
        seg_end = points[i + 1][0] if i + 1 < len(points) else end
        seg_end = min(seg_end, end)
        if seg_end > seg_start:
            segments.append((v, (seg_end - seg_start).total_seconds()))
    if not segments:
        return None
    total = sum(s for _, s in segments)
    if total <= 0:
        return None
    vals = [v for v, _ in segments]
    weights = [s for _, s in segments]
    return {
        "mean": sum(v * s for v, s in segments) / total,
        "min": min(vals),
        "max": max(vals),
        "median": weighted_quantile(vals, weights, 0.5),
        "observed_days": round(total / 86400, 2),
        "values": vals,
        "weights": weights,
    }


def window(end: datetime, days: int) -> tuple[datetime, datetime]:
    return end - timedelta(days=days), end


# --- probabilities ------------------------------------------------------------------


def dirichlet_posterior(
    counts: dict[str, float], prior: dict[str, float], strength: float
) -> dict[str, float]:
    """Posterior mean of a Dirichlet(strength * prior) after observing counts."""
    keys = list(prior)
    n = sum(counts.get(k, 0.0) for k in keys)
    denom = n + strength
    return {k: (counts.get(k, 0.0) + strength * prior[k]) / denom for k in keys}


def brier(probs: dict[str, float], outcome: str) -> float:
    return sum((p - (1.0 if k == outcome else 0.0)) ** 2 for k, p in probs.items())


def log_loss(probs: dict[str, float], outcome: str, eps: float = 1e-6) -> float:
    return -math.log(max(eps, probs.get(outcome, 0.0)))


def shrink(value: float, n: float, k: float, towards: float = 0.0) -> float:
    """Empirical-Bayes style shrinkage: n/(n+k) of the signal, the rest towards the prior."""
    if n <= 0:
        return towards
    return towards + (value - towards) * n / (n + k)
