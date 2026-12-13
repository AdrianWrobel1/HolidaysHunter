"""Deal model v2: statistics, Polish calendar, seasonality, variants, forecast, backtest."""

import math
import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.deals import stats
from app.deals.backtest import HistoricOffer, auc, run_backtest
from app.deals.calendar_pl import classify, easter, ferie_share, is_high_season
from app.deals.engine import MarketIndex, OfferSnapshot, PricePoint, analyze_history
from app.deals.forecast import (
    EmpiricalForecaster,
    TrackedVariant,
    forecast_offer,
    label_samples,
    prior,
    recommend,
)
from app.deals.refresh import max_alert_age, refresh_interval
from app.deals.seasonality import estimate_factors
from app.deals.value import flight_quality, offer_warnings
from app.deals.variant import current_segment, product_fp_for, variant_key_for

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def snap(key, price, *, hotel=None, dep=date(2027, 6, 10), history=None, rating=None, nights=7):
    return OfferSnapshot(
        key=key, provider="itaka", hotel_name=hotel or f"Hotel {key}", country="Grecja",
        region="Kreta", meal_type="all_inclusive", adults=2, children=0, hotel_stars=4.0,
        duration_nights=nights, departure_date=dep, price_per_person=price,
        history=history or [], hotel_rating=rating,
    )


# --- statistics -----------------------------------------------------------------------


def test_robust_stats():
    xs = [10, 11, 12, 13, 14, 100]
    assert stats.median(xs) == 12.5
    assert stats.mad(xs) == 1.5
    assert stats.modified_z(100, xs) > stats.OUTLIER_Z  # the 100 is an outlier
    assert abs(stats.modified_z(12, xs)) < 1
    assert stats.midrank_percentile(12, [10, 12, 14]) == 0.5
    assert stats.midrank_percentile(9, [10, 12, 14]) == 0.0


def test_median_ci_is_distribution_free_order_statistic():
    xs = list(range(1, 21))  # n=20: 1 - 2 P(Bin(20, .5) <= 5) = 0.959 >= 0.90; k=7 gives 0.885
    lo, hi = stats.median_ci(xs, 0.90)
    assert (lo, hi) == (6, 15)
    assert stats.median_ci([1, 2, 3], 0.90) is None  # too few for 90%


def test_time_weighted_stats_step_function():
    t0 = NOW - timedelta(days=10)
    pts = [(t0, 100.0), (t0 + timedelta(days=8), 80.0)]
    tw = stats.time_weighted_stats(pts, t0, NOW)
    # 8 days at 100, 2 days at 80 -> 96
    assert math.isclose(tw["mean"], 96.0)
    assert tw["min"] == 80.0 and tw["observed_days"] == 10.0


def test_dirichlet_posterior_moves_from_prior_to_data():
    p = {"a": 0.5, "b": 0.5}
    assert stats.dirichlet_posterior({}, p, 20) == p
    post = stats.dirichlet_posterior({"a": 80, "b": 0}, p, 20)
    assert math.isclose(post["a"], 0.9)


# --- calendar & seasonality ----------------------------------------------------------


def test_polish_calendar():
    assert easter(2027) == date(2027, 3, 28)
    assert easter(2026) == date(2026, 4, 5)
    assert 0.3 < ferie_share(date(2027, 1, 20)) < 0.4  # group 1 (śląskie, dolnośląskie, ...)
    assert ferie_share(date(2027, 3, 10)) == 0
    assert classify(date(2027, 2, 3)).season == "ferie"
    assert classify(date(2027, 8, 5)).season == "summer_peak" and classify(date(2027, 8, 5)).peak
    assert classify(date(2027, 3, 26)).season == "easter"
    assert classify(date(2027, 10, 15)).season == "off"
    assert classify(date(2026, 12, 28)).season == "christmas"
    assert is_high_season(date(2027, 7, 30)) and not is_high_season(date(2027, 10, 10))


def test_season_factor_estimated_from_same_hotels():
    rng = random.Random(3)
    offers = []
    for h in range(40):
        base = rng.uniform(300, 700)  # hotels differ a lot in price level
        for d in (date(2027, 10, 10), date(2027, 10, 20)):
            offers.append(snap(f"{h}{d}", base * 7 * rng.uniform(0.97, 1.03), hotel=f"H{h}", dep=d))
        offers.append(snap(f"{h}f", base * 1.4 * 7 * rng.uniform(0.97, 1.03), hotel=f"H{h}", dep=date(2027, 2, 3)))
    f = estimate_factors(offers)
    assert f.source == "estimated"
    # 40 linked obs, shrink K=30: between prior 1.30 and true 1.40, closer to the data
    assert 1.34 < f.multiplier["ferie"] < 1.40


def test_seasonal_adjustment_in_market():
    # target in October; comparables in ferie cost 30% more (prior multiplier)
    target = snap("t", 3500.0, dep=date(2027, 10, 15))
    comps = [snap(f"c{i}", 3500 * 1.0 + i, dep=date(2027, 10, 20)) for i in range(10)]
    res = MarketIndex([*comps, target]).score(target, now=NOW)
    assert abs(res.discount_pct) < 1
    assert res.season["class"] == "off"


# --- variants ---------------------------------------------------------------------------


def _norm(**kw):
    base = dict(
        provider=SimpleNamespace(value="itaka"), hotel_code="FUEPRIN", hotel_name="Princess",
        country="Hiszpania", departure_date=date(2027, 1, 17), duration_nights=7,
        departure_city="Warszawa", meal_type=SimpleNamespace(value="all_inclusive"), adults=2,
        children=0, room_code="DBL", return_date=date(2027, 1, 24),
        transport_type=SimpleNamespace(value="flight"), outbound_time="06:00", return_time="20:00",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_variant_key_and_product_fingerprint():
    a = _norm()
    assert variant_key_for(a) == variant_key_for(_norm())
    assert variant_key_for(a) != variant_key_for(_norm(adults=3))  # party is part of the variant
    assert variant_key_for(a) != variant_key_for(_norm(duration_nights=10))
    assert variant_key_for(a) != variant_key_for(_norm(room_code="DHS"))
    # flight time is the product, not the variant
    assert variant_key_for(a) == variant_key_for(_norm(outbound_time="05:00"))
    assert product_fp_for(a) != product_fp_for(_norm(outbound_time="05:00"))


def test_current_segment_starts_at_product_change():
    rows = [SimpleNamespace(product_fp=None), SimpleNamespace(product_fp="A"),
            SimpleNamespace(product_fp="B"), SimpleNamespace(product_fp="B")]
    assert len(current_segment(rows, "B")) == 2
    assert len(current_segment(rows, "A")) == 0
    assert len(current_segment(rows[:2], "A")) == 2  # pre-v2 rows stay compatible


# --- engine -------------------------------------------------------------------------------


def test_fake_promo_is_detected_and_penalised():
    hike_then_drop = [
        PricePoint(3000.0, NOW - timedelta(days=20)),
        PricePoint(3600.0, NOW - timedelta(days=5)),  # hike
        PricePoint(3000.0, NOW - timedelta(hours=10)),  # "-17%" back to where it was
    ]
    real_drop = [
        PricePoint(3600.0, NOW - timedelta(days=20)),
        PricePoint(3000.0, NOW - timedelta(hours=10)),
    ]
    h = analyze_history(snap("t", 3000.0, history=hike_then_drop), now=NOW)
    assert h["fake_promo"] is True and h["last_drop"]["claimed_pct"] == 16.7
    assert h["last_drop"]["real_pct"] == 0.0
    market = [snap(f"m{i}", 3300 + i * 30) for i in range(20)]
    fake = snap("f", 3000.0, history=hike_then_drop)
    real = snap("r", 3000.0, history=real_drop)
    rf = MarketIndex([*market, fake]).score(fake, now=NOW)
    rr = MarketIndex([*market, real]).score(real, now=NOW)
    assert "fake_promo" in rf.flags and "fake_promo" not in rr.flags
    assert rr.score > rf.score
    assert any("Pozorna" in r or "cofa niedawną podwyżkę" in r for r in rf.reasons)


def test_new_offer_not_penalised_for_missing_history():
    market = [snap(f"m{i}", 3300 + i * 30) for i in range(20)]
    new = snap("n", 3000.0)
    flat = snap("f", 3000.0, history=[PricePoint(3000.0, NOW - timedelta(days=30))])
    assert MarketIndex([*market, new]).score(new, now=NOW).score >= MarketIndex(
        [*market, flat]).score(flat, now=NOW).score - 1


def test_market_details_and_time_weighted_history():
    market = [snap(f"m{i}", 3300 + i * 30) for i in range(20)]
    hist = [PricePoint(3600.0, NOW - timedelta(days=60)), PricePoint(3200.0, NOW - timedelta(days=2))]
    res = MarketIndex([*market, snap("t", 3200.0, history=hist)]).score(snap("t", 3200.0, history=hist), now=NOW)
    j = res.to_json()
    assert j["model_version"] == "v2"
    assert j["market"]["median_ci90"] and j["market"]["percentile"] is not None
    assert j["history"]["twap_30d"] > 3200 and j["history"]["min_90d"] == 3200.0
    assert {"market", "history"} <= set(j["components"])


def test_quality_component_rewards_better_rated_hotel():
    market = [snap(f"m{i}", 3300 + i * 30, rating=7.5) for i in range(20)]
    good = snap("g", 3500.0, rating=9.2)
    poor = snap("p", 3500.0, rating=6.0)
    assert MarketIndex([*market, good]).score(good, now=NOW).score > MarketIndex(
        [*market, poor]).score(poor, now=NOW).score


# --- forecast -------------------------------------------------------------------------------


def _variant(key, dep, prices, *, first=None, last=None, available=True):
    first = first or prices[0][0]
    return TrackedVariant(key, dep, first, last or NOW, available, prices)


def test_label_samples_outcomes_and_censoring():
    t0 = NOW - timedelta(days=30)
    dep = (NOW + timedelta(days=20)).date()
    v = _variant("a", dep, [(t0, 1000.0), (t0 + timedelta(days=10), 900.0)])
    s = label_samples([v], as_of=NOW)
    assert s[0].outcome == "flat"  # day 0 -> day 7 unchanged
    assert any(x.outcome == "drop" for x in s)  # windows that contain the -10%
    assert max(x.t for x in s) <= NOW - timedelta(days=7)  # no look-ahead
    gone = _variant("g", dep, [(t0, 1000.0)], last=t0 + timedelta(days=3), available=False)
    sg = label_samples([gone], as_of=NOW)
    assert sg and {x.outcome for x in sg} == {"gone"}  # every observed anchor reaching it


def test_forecaster_learns_and_recommends():
    dep_off = date(2027, 10, 20)
    model = EmpiricalForecaster()
    assert model.predict(10, dep_off)["p"] == pytest.approx(prior("8-14", False), abs=1e-3)
    # many variants that always drop 10% in the last two weeks
    variants = []
    for i in range(60):
        dep = (NOW + timedelta(days=3)).date()
        start = NOW - timedelta(days=12)
        variants.append(_variant(f"v{i}", dep, [(start, 2000.0), (start + timedelta(days=4), 1800.0)]))
    model.fit(label_samples(variants, as_of=NOW))
    p = model.predict(10, (NOW + timedelta(days=3)).date())  # same (off-season) stratum
    assert p["p"]["drop"] > prior("8-14", False)["drop"]
    rec = recommend({"p": {"drop": 0.7, "flat": 0.2, "rise": 0.05, "gone": 0.05},
                     "expected_drop_pct": 8.0, "expected_rise_pct": 5.0}, 2000.0, 2100.0)
    assert rec["action"] == "wait" and rec["expected_cost_of_waiting_pp"] < 0
    rec = recommend({"p": {"drop": 0.05, "flat": 0.4, "rise": 0.35, "gone": 0.2},
                     "expected_drop_pct": 5.0, "expected_rise_pct": 6.0}, 2000.0, 2600.0)
    assert rec["action"] == "buy_now"
    f = forecast_offer(EmpiricalForecaster(), departure_date=date(2027, 8, 5), price=3000.0,
                       typical_price=3200.0, now=NOW)
    assert f["high_season"] and f["recommendation"]["action"] in ("buy_now", "no_signal", "wait")


# --- backtest ---------------------------------------------------------------------------------


def test_backtest_on_synthetic_history():
    rng = random.Random(7)
    offers = []
    for i in range(80):
        first = NOW - timedelta(days=70)
        dep = (NOW + timedelta(days=rng.randint(5, 40))).date()
        price = rng.uniform(2500, 3500)
        prices = [(first, price)]
        t = first
        while t < NOW - timedelta(days=1):
            t += timedelta(days=rng.randint(3, 9))
            price *= rng.choice([0.94, 0.97, 1.0, 1.03])  # drift down: waiting pays
            prices.append((t, round(price)))
        v = _variant(f"o{i}", dep, prices, first=first, last=NOW)
        s = snap(f"o{i}", prices[-1][1], hotel=f"H{i % 30}", dep=dep)
        offers.append(HistoricOffer(variant=v, snapshot=s))
    report = run_backtest(offers, weeks=4, final=NOW)
    fc = report["forecast"]
    assert fc["test_samples"] > 100
    assert fc["brier"]["model"] <= fc["brier"]["prior_only"] + 0.02
    assert report["deal_score"]["scored"] > 0
    assert len(report["deal_score"]["bands"]) == 4


def test_auc():
    assert auc([3, 4], [1, 2]) == 1.0
    assert auc([1], [1]) == 0.5
    assert auc([], [1]) is None


# --- flights, refresh -------------------------------------------------------------------------


def test_flight_quality_and_warnings():
    good = SimpleNamespace(duration_nights=7, outbound_time="06:00", return_time="20:00",
                           price_per_person=Decimal(3000))
    bad = SimpleNamespace(duration_nights=7, outbound_time="18:00", return_time="07:00",
                          price_per_person=Decimal(3000))
    g, b = flight_quality(good), flight_quality(bad)
    assert g["effective_days"] > b["effective_days"]
    assert b["effective_days"] == 6.0 and b["lost_days"] == 2.0
    codes = {w["code"] for w in offer_warnings(SimpleNamespace(**bad.__dict__, meal_type="all_inclusive"))}
    assert {"late_outbound", "early_return"} <= codes


def test_refresh_policy():
    today = date(2027, 1, 1)
    assert refresh_interval(date(2027, 1, 3), today) == timedelta(hours=1)
    assert refresh_interval(date(2027, 1, 20), today) == timedelta(hours=6)
    assert refresh_interval(date(2027, 6, 1), today) == timedelta(hours=24)
    assert max_alert_age(date(2027, 1, 3), today) == timedelta(hours=3)
    assert max_alert_age(date(2027, 6, 1), today) == timedelta(hours=36)


def test_median_ci_large_sample_does_not_overflow():
    lo, hi = stats.median_ci(list(range(2000)), 0.90)
    assert 950 < lo < 1000 < hi < 1050


def test_gone_label_waits_until_disappearance_was_observed():
    t0 = NOW - timedelta(days=30)
    dep = (NOW + timedelta(days=30)).date()
    v = TrackedVariant("g", dep, t0, t0 + timedelta(days=3), False, [(t0, 1000.0)],
                       gone_observed_at=t0 + timedelta(days=6))
    # at as_of = day 5 we had not yet seen it missing: no "gone" label, history censored
    assert not any(s.outcome == "gone" for s in label_samples([v], as_of=t0 + timedelta(days=5)))
    assert any(s.outcome == "gone" for s in label_samples([v], as_of=NOW))


def test_backtest_censors_unresolved_follow_up():
    from app.deals.backtest import _future_min

    t0 = NOW - timedelta(days=5)
    v = TrackedVariant("a", (NOW + timedelta(days=60)).date(), t0, NOW, True, [(t0, 1000.0)])
    assert _future_min(v, t0, NOW) == (False, None)  # 14-day window not over yet
    old = TrackedVariant("b", (NOW + timedelta(days=60)).date(), t0 - timedelta(days=30), NOW, True,
                         [(t0 - timedelta(days=30), 1000.0), (t0 - timedelta(days=25), 900.0)])
    assert _future_min(old, t0 - timedelta(days=30), NOW) == (True, 900.0)


def test_board_change_starts_new_segment():
    assert product_fp_for(_norm()) != product_fp_for(_norm(meal_type=SimpleNamespace(value="bed_and_breakfast")))


def test_gone_after_last_sighting_still_labelled():
    first = datetime(2027, 10, 1, 12, tzinfo=UTC)
    last = datetime(2027, 10, 11, 11, tzinfo=UTC)
    v = TrackedVariant("g", date(2027, 11, 20), first, last, False, [(first, 1000.0)],
                       gone_observed_at=datetime(2027, 10, 11, 13, tzinfo=UTC))
    outcomes = [s.outcome for s in label_samples([v], as_of=datetime(2027, 11, 1, tzinfo=UTC))]
    assert outcomes[-1] == "gone" and outcomes.count("flat") == 3


def test_gone_labels_reach_close_departure_bucket():
    first = datetime(2026, 12, 20, 12, tzinfo=UTC)
    last = datetime(2027, 1, 15, 12, tzinfo=UTC)
    v = TrackedVariant("g", date(2027, 1, 20), first, last, False, [(first, 1000.0)],
                       gone_observed_at=datetime(2027, 1, 16, 8, tzinfo=UTC))
    gone = [s for s in label_samples([v], as_of=datetime(2027, 2, 1, tzinfo=UTC)) if s.outcome == "gone"]
    assert {s.lead_days <= 7 for s in gone} == {True, False}  # both 8-14 and 0-7 strata
