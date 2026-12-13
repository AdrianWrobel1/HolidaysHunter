"""Walk-forward backtest of the deal model on stored price history.

Run against the real database:

    docker compose -f docker-compose.prod.yml exec backend python -m app.deals.backtest --weeks 8

Two questions, both answered without look-ahead (only data known at each cutoff is used):

1. Forecast calibration. For weekly cutoffs T, the forecaster is fitted on samples whose
   7-day horizon ended before T and evaluated on samples that start in [T, T + 7d).
   Metrics: multi-class Brier score and log loss vs two baselines (prior only, and the
   empirical frequencies of the training set = "climatology"); a reliability table;
   and the realised value of the buy/wait rule vs "always buy" and "always wait".

2. Deal-score validity. At each cutoff the market is rebuilt from the prices in force at T
   (prices are step functions, so this is exact), every offer is scored, and we check
   whether high scores were good buys in hindsight: "no materially cheaper price
   (>= 3%) for the same variant later". Metrics: ROC AUC (Mann-Whitney U), and hit-rate /
   average later saving by score band.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.deals import stats
from app.deals.engine import MarketIndex, OfferSnapshot, PricePoint
from app.deals.forecast import (
    OUTCOMES,
    EmpiricalForecaster,
    TrackedVariant,
    label_samples,
    recommend,
)
from app.deals.seasonality import estimate_factors

GOOD_BUY_TOLERANCE = 0.03
FOLLOW_UP = timedelta(days=14)  # "good buy" = nothing >= 3% cheaper within 14 days
SCORE_BANDS = [(0, 42), (42, 62), (62, 80), (80, 101)]


@dataclass
class HistoricOffer:
    """What the backtest needs from an Offer row (see from_offer)."""

    variant: TrackedVariant
    snapshot: OfferSnapshot  # static attributes; price/history are replaced per cutoff


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def from_offer(offer) -> HistoricOffer | None:
    from app.deals.service import snapshot_from_offer, tracked_from_offer

    tracked = tracked_from_offer(offer)
    if tracked is None:
        return None
    return HistoricOffer(variant=tracked, snapshot=snapshot_from_offer(offer))


# --- 1. forecast -------------------------------------------------------------------


def _reliability(rows: list[tuple[dict, str]], bins: int = 5) -> dict:
    out: dict = {}
    for k in OUTCOMES:
        table = defaultdict(lambda: [0, 0.0, 0])  # n, sum p, hits
        for probs, outcome in rows:
            b = min(bins - 1, int(probs[k] * bins))
            cell = table[b]
            cell[0] += 1
            cell[1] += probs[k]
            cell[2] += outcome == k
        out[k] = [
            {
                "bin": f"{b / bins:.1f}-{(b + 1) / bins:.1f}",
                "n": n,
                "mean_p": round(sp / n, 3),
                "observed": round(h / n, 3),
            }
            for b, (n, sp, h) in sorted(table.items())
        ]
    return out


def backtest_forecast(
    variants: Sequence[TrackedVariant], cutoffs: Sequence[datetime], final: datetime
) -> dict:
    all_samples = label_samples(variants, as_of=final)
    rows: list[tuple[dict, str]] = []
    base_prior: list[float] = []
    base_clim: list[float] = []
    model_brier: list[float] = []
    ll_model: list[float] = []
    ll_prior: list[float] = []
    policy, always_wait, oracle = [], [], []
    for cut in cutoffs:
        train = label_samples(variants, as_of=cut)
        model = EmpiricalForecaster().fit(train)
        prior_only = EmpiricalForecaster()
        freq = defaultdict(float)
        for s in train:
            freq[s.outcome] += 1
        total = sum(freq.values())
        clim = {k: (freq[k] + 1) / (total + len(OUTCOMES)) for k in OUTCOMES}
        test = [s for s in all_samples if cut <= s.t < cut + timedelta(days=7)]
        for s in test:
            dep = s.t.date() + timedelta(days=s.lead_days)
            f = model.predict(s.lead_days, dep)
            p0 = prior_only.predict(s.lead_days, dep)["p"]
            probs = f["p"]
            rows.append((probs, s.outcome))
            model_brier.append(stats.brier(probs, s.outcome))
            base_prior.append(stats.brier(p0, s.outcome))
            base_clim.append(stats.brier(clim, s.outcome))
            ll_model.append(stats.log_loss(probs, s.outcome))
            ll_prior.append(stats.log_loss(p0, s.outcome))
            # realised cost of waiting one horizon (per person); gone = switching floor
            wait_cost = s.change * s.price if s.outcome != "gone" else 0.02 * s.price
            action = recommend(f, s.price, None)["action"]
            policy.append(-wait_cost if action == "wait" else 0.0)
            always_wait.append(-wait_cost)
            oracle.append(max(0.0, -wait_cost))

    def mean(xs: list[float]) -> float | None:
        return round(statistics.fmean(xs), 4) if xs else None

    return {
        "test_samples": len(rows),
        "brier": {"model": mean(model_brier), "prior_only": mean(base_prior), "climatology": mean(base_clim)},
        "brier_skill_vs_prior": (
            round(1 - statistics.fmean(model_brier) / statistics.fmean(base_prior), 4)
            if model_brier and statistics.fmean(base_prior) > 0 else None
        ),
        "log_loss": {"model": mean(ll_model), "prior_only": mean(ll_prior)},
        "outcome_rates": {
            k: round(sum(1 for _, o in rows if o == k) / len(rows), 3) if rows else None for k in OUTCOMES
        },
        "reliability": _reliability(rows) if rows else {},
        "decision_saving_pp": {
            "always_buy": 0.0,
            "model": mean(policy),
            "always_wait": mean(always_wait),
            "oracle": mean(oracle),
        },
    }


# --- 2. deal score validity ----------------------------------------------------------


def _price_at(v: TrackedVariant, t: datetime) -> float | None:
    if t < _aware(v.first_seen_at) or t > _aware(v.last_seen_at):
        return None
    value = stats.step_value_at([(_aware(a), p) for a, p in v.prices], t)
    return value if value is not None else v.prices[0][1]


def _future_min(v: TrackedVariant, t: datetime, final: datetime) -> tuple[bool, float | None]:
    """(resolved, min price in (t, t + FOLLOW_UP]) - unresolved windows are censored.

    The window is resolved when it ended before `final` and we watched the variant until
    its end, or when the variant left the market (gone / departed) before that.
    """
    dep = datetime.combine(v.departure_date, datetime.min.time(), tzinfo=UTC)
    end = min(t + FOLLOW_UP, dep)
    last = _aware(v.last_seen_at)
    left_market = not v.is_available and last < end
    if not left_market and (end > final or last < end):
        return False, None
    later = [p for a, p in v.prices if t < _aware(a) <= end]
    return True, (min(later) if later else None)


def auc(pos: Sequence[float], neg: Sequence[float]) -> float | None:
    """ROC AUC = P(score_pos > score_neg) (Mann-Whitney U, ties count half)."""
    if not pos or not neg:
        return None
    wins = 0.0
    for p in pos:
        for n in neg:
            wins += 1.0 if p > n else 0.5 if p == n else 0.0
    return wins / (len(pos) * len(neg))


def backtest_scores(
    offers: Sequence[HistoricOffer], cutoffs: Sequence[datetime], final: datetime
) -> dict:
    scored: list[tuple[int, bool, float]] = []  # score, good buy, later saving %
    censored = 0
    for cut in cutoffs:
        alive: list[tuple[HistoricOffer, OfferSnapshot]] = []
        for o in offers:
            if o.variant.departure_date <= cut.date():
                continue
            price = _price_at(o.variant, cut)
            if price is None:
                continue
            hist = [PricePoint(p, a) for a, p in o.variant.prices if _aware(a) <= cut]
            snap = OfferSnapshot(**{**o.snapshot.__dict__, "price_per_person": price, "history": hist})
            alive.append((o, snap))
        if not alive:
            continue
        snaps = [s for _, s in alive]
        index = MarketIndex(snaps, factors=estimate_factors(snaps))
        for o, snap in alive:
            res = index.score(snap, now=cut)
            if res.score is None:
                continue
            resolved, fmin = _future_min(o.variant, cut, final)
            if not resolved:
                censored += 1
                continue
            saving = (snap.price_per_person - fmin) / snap.price_per_person if fmin else 0.0
            scored.append((res.score, saving < GOOD_BUY_TOLERANCE, round(saving * 100, 2)))

    bands = []
    for lo, hi in SCORE_BANDS:
        rows = [r for r in scored if lo <= r[0] < hi]
        bands.append(
            {
                "band": f"{lo}-{hi - 1}",
                "n": len(rows),
                "good_buy_rate": round(sum(r[1] for r in rows) / len(rows), 3) if rows else None,
                "mean_later_saving_pct": round(statistics.fmean(r[2] for r in rows), 2) if rows else None,
            }
        )
    a = auc([s for s, g, _ in scored if g], [s for s, g, _ in scored if not g])
    return {"scored": len(scored), "censored": censored, "auc_good_buy": round(a, 3) if a is not None else None, "bands": bands}


def run_backtest(offers: Sequence[HistoricOffer], *, weeks: int = 8, final: datetime | None = None) -> dict:
    final = final or datetime.now(UTC)
    cutoffs = [final - timedelta(days=7 * k) for k in range(weeks, 0, -1)]
    variants = [o.variant for o in offers]
    return {
        "generated_at": final.isoformat(),
        "variants": len(variants),
        "cutoffs": [c.date().isoformat() for c in cutoffs],
        "forecast": backtest_forecast(variants, cutoffs, final),
        "deal_score": backtest_scores(offers, cutoffs, final),
        "note": (
            "Wyniki dotyczą tylko ofert, które śledziliśmy; oferta znikająca z listy "
            "liczy się jako 'gone' (wyprzedana lub wycofana - tego nie rozróżniamy)."
        ),
    }


async def _main(weeks: int, out: str | None) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.database.session import async_session_factory
    from app.models.offer import Offer

    async with async_session_factory() as session:
        rows = (
            await session.execute(select(Offer).options(selectinload(Offer.price_history)))
        ).scalars().all()
        offers = [h for h in (from_offer(o) for o in rows) if h is not None]
    report = run_backtest(offers, weeks=weeks)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtest the deal model on stored price history")
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    asyncio.run(_main(args.weeks, args.out))
