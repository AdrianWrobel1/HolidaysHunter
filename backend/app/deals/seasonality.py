"""Season price multipliers estimated from our own offers (hotel fixed-effects model).

Model (log-linear hedonic regression with hotel fixed effects):

    log PPN_ij = alpha_i + beta_s(j) + e_ij

i = hotel x board x party (the "product"), s(j) = season class of departure j.
beta_off = 0. It is solved by alternating projections (backfitting): alternately set
alpha_i to the mean residual of product i and beta_s to the mean residual of season s.
Only products seen in at least two season classes identify beta, so a hotel that
is simply expensive never looks like an expensive season (the repeat-sales idea of
Bailey, Muth & Nourse 1963 / Case & Shiller 1987).

Each estimated beta_s is shrunk towards the log prior multiplier from calendar_pl:

    beta_s* = w * beta_s + (1 - w) * log(prior_s),   w = n_s / (n_s + K)

n_s = number of within-product observations in season s that are linked to another season.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.deals.calendar_pl import PRIOR_MULTIPLIER, SEASON_CLASSES, season_of

SHRINK_K = 30.0
ITERATIONS = 25


@dataclass
class SeasonFactors:
    multiplier: dict[str, float] = field(default_factory=lambda: dict(PRIOR_MULTIPLIER))
    support: dict[str, int] = field(default_factory=dict)
    source: str = "prior"

    def ratio(self, target_season: str, other_season: str) -> float:
        """Multiply an `other_season` price by this to express it in `target_season` terms."""
        return self.multiplier.get(target_season, 1.0) / self.multiplier.get(other_season, 1.0)

    def to_json(self) -> dict:
        return {
            "multiplier": {k: round(v, 3) for k, v in self.multiplier.items()},
            "support": self.support,
            "source": self.source,
        }


PRIOR_FACTORS = SeasonFactors()


def estimate_factors(offers: Iterable, *, shrink_k: float = SHRINK_K) -> SeasonFactors:
    """Estimate season multipliers from OfferSnapshot-like objects (needs hotel_key,
    meal_type, adults, children, departure_date, ppn)."""
    rows: list[tuple[tuple, str, float]] = []
    for o in offers:
        if o.ppn <= 0:
            continue
        # children's ages change the price, so another party is another product
        product = (o.hotel_key, o.meal_type, o.adults, o.children, getattr(o, "party_key", "") or "")
        rows.append((product, season_of(o.departure_date), math.log(o.ppn)))

    seasons_per_product: dict[tuple, set[str]] = defaultdict(set)
    for product, season, _ in rows:
        seasons_per_product[product].add(season)
    linked = [r for r in rows if len(seasons_per_product[r[0]]) >= 2]
    if not linked:
        return SeasonFactors()

    beta = {s: 0.0 for s in SEASON_CLASSES}
    alpha: dict[tuple, float] = {}
    for _ in range(ITERATIONS):
        sums: dict[tuple, list[float]] = defaultdict(list)
        for product, season, y in linked:
            sums[product].append(y - beta[season])
        alpha = {p: sum(v) / len(v) for p, v in sums.items()}
        by_season: dict[str, list[float]] = defaultdict(list)
        for product, season, y in linked:
            by_season[season].append(y - alpha[product])
        off_mean = sum(by_season["off"]) / len(by_season["off"]) if by_season.get("off") else None
        for s in SEASON_CLASSES:
            if by_season.get(s):
                beta[s] = sum(by_season[s]) / len(by_season[s])
        # anchor: off = 0 when observed, else anchor to the prior of the best-supported season
        if off_mean is not None:
            anchor = beta["off"]
        else:
            best = max(by_season, key=lambda s: len(by_season[s]))
            anchor = beta[best] - math.log(PRIOR_MULTIPLIER[best])
        beta = {s: b - anchor for s, b in beta.items()}

    support = defaultdict(int)
    for _, season, _ in linked:
        support[season] += 1
    multiplier: dict[str, float] = {}
    for s in SEASON_CLASSES:
        n = support.get(s, 0)
        w = n / (n + shrink_k)
        prior = math.log(PRIOR_MULTIPLIER[s])
        est = beta[s] if n else prior
        multiplier[s] = math.exp(w * est + (1 - w) * prior)
    multiplier["off"] = 1.0
    return SeasonFactors(multiplier=multiplier, support=dict(support), source="estimated")
