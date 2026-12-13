"""Deal engine: price vs median of similar offers + own price history."""

from datetime import UTC, date, datetime, timedelta

from app.deals.engine import (
    LABEL_GREAT,
    LABEL_UNKNOWN,
    MarketIndex,
    OfferSnapshot,
    PricePoint,
    analyze_history,
    label_for,
)

NOW = datetime(2027, 3, 1, 12, tzinfo=UTC)


def snap(key, price, *, hotel=None, region="Kreta", stars=4.0, nights=7, dep=date(2027, 6, 10),
         meal="all_inclusive", adults=2, children=0, country="Grecja", history=None):
    return OfferSnapshot(
        key=key, provider="itaka", hotel_name=hotel or f"Hotel {key}", country=country,
        region=region, meal_type=meal, adults=adults, children=children, hotel_stars=stars,
        duration_nights=nights, departure_date=dep, price_per_person=price, history=history or [],
    )


def market(n=20, price=3500.0, **kw):
    # prices spread evenly around `price` so the median is exactly `price`
    return [snap(f"m{i}", price + (i - (n - 1) / 2) * 20, **kw) for i in range(n)]


def test_cheaper_than_market_scores_high_and_explains_why():
    target = snap("t", 2800.0)
    result = MarketIndex([*market(), target]).score(target, now=NOW)
    assert result.comparables == 20
    assert result.market_scope == "region"
    assert result.discount_pct == 20.0
    # v2: tanh(20/25) = 0.66 of the 50-point core range (docs/deal-model.md, calibration)
    assert result.score == 83
    assert "outlier_low" in result.flags  # 20% below a +-5% market is a robust outlier
    assert result.label == LABEL_GREAT
    assert result.confidence == "high"
    assert "Taniej o 20%" in result.reasons[0]
    assert "700 zł mniej na osobę" in result.reasons[0]


def test_typical_price_is_50_and_pricier_is_below():
    typical = snap("t", 3500.0)
    assert MarketIndex([*market(), typical]).score(typical, now=NOW).score == 50
    pricey = snap("p", 4200.0)
    res = MarketIndex([*market(), pricey]).score(pricey, now=NOW)
    assert res.score == 17
    assert "Drożej o 20%" in res.reasons[0]


def test_not_comparable_offers_are_ignored():
    target = snap("t", 2800.0)
    noise = (
        market(10, price=1000.0, meal="bed_and_breakfast")  # other board
        + market(10, price=1000.0, stars=2.0)  # other standard
        + market(10, price=1000.0, nights=14)  # much longer stay
        + market(10, price=1000.0, dep=date(2027, 9, 1))  # other season
        + market(10, price=1000.0, adults=1)  # other travellers
        + market(10, price=1000.0, country="Turcja")
    )
    res = MarketIndex([*noise, target]).score(target, now=NOW)
    assert res.score is None
    assert res.label == LABEL_UNKNOWN
    assert res.comparables == 0


def test_flight_packages_and_self_transport_are_separate_markets():
    target = snap("t", 2800.0)
    drive = market(20, price=1500.0)
    for o in drive:
        o.transport_type = "self_transport"
    res = MarketIndex([*drive, *market(), target]).score(target, now=NOW)
    assert res.comparables == 20
    assert res.discount_pct == 20.0


def test_same_hotel_same_day_is_not_its_own_benchmark():
    target = snap("t", 3000.0, hotel="Aldemar")
    clones = [snap(f"c{i}", 6000.0, hotel="Aldemar") for i in range(10)]  # other airports
    res = MarketIndex([*clones, *market(), target]).score(target, now=NOW)
    assert res.comparables == 20


def test_falls_back_to_country_when_region_is_thin():
    target = snap("t", 2800.0, region="Kos")
    res = MarketIndex([*market(), target]).score(target, now=NOW)
    assert res.market_scope == "country"
    assert res.confidence == "medium"


def test_few_comparables_shrink_score_and_lower_confidence():
    target = snap("t", 2800.0)
    res = MarketIndex([*market(5), target]).score(target, now=NOW)
    assert res.confidence == "low"
    assert 50 < res.score < 80


def test_history_bonus_and_lowest_price_reason():
    history = [
        PricePoint(3600.0, NOW - timedelta(days=20)),
        PricePoint(3400.0, NOW - timedelta(days=10)),
        PricePoint(3000.0, NOW - timedelta(days=1)),
    ]
    target = snap("t", 3000.0, history=history)
    plain = snap("u", 3000.0)
    with_history = MarketIndex([*market(), target]).score(target, now=NOW)
    without = MarketIndex([*market(), plain]).score(plain, now=NOW)
    assert with_history.score > without.score
    assert with_history.history["is_lowest"] is True
    assert any("Najniższa cena tej oferty" in r for r in with_history.reasons)
    assert any("potaniała o 12%" in r for r in with_history.reasons)


def test_analyze_history_without_changes():
    h = analyze_history(snap("t", 3000.0, history=[PricePoint(3000.0, NOW)]), now=NOW)
    assert h["points"] == 1
    assert h["is_lowest"] is False


def test_labels():
    assert label_for(None) == LABEL_UNKNOWN
    assert label_for(85) == "Super okazja"
    assert label_for(65) == "Dobra cena"
    assert label_for(50) == "Cena typowa"
    assert label_for(30) == "Drożej niż zwykle"
