"""Alert validation and best-time-to-buy curve."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from app.deals.best_time import TrackedOffer, build_curve, price_at, recommend
from app.deals.validation import validate_offer

NOW = datetime(2027, 3, 1, 12, tzinfo=UTC)


def offer(**kw):
    base = dict(
        is_available=True, offer_url="https://www.itaka.pl/x", departure_date=date(2027, 4, 1),
        return_date=date(2027, 4, 8), duration_nights=7, price_per_person=3000,
        price_total=6000, adults=2, children=0, last_seen_at=NOW - timedelta(hours=1),
        price_history=[],
    )
    base.update(kw)
    return SimpleNamespace(**base)


def ph(price, when):
    return SimpleNamespace(price_per_person=price, recorded_at=when)


def test_valid_offer_passes():
    assert validate_offer(offer(), now=NOW).ok


def test_each_broken_field_is_reported():
    cases = {
        "oferta niedostępna": dict(is_available=False),
        "brak linku": dict(offer_url=None),
        "termin wylotu minął": dict(departure_date=date(2027, 2, 1), return_date=date(2027, 2, 8)),
        "daty nie zgadzają się": dict(return_date=date(2027, 4, 15)),
        "nierealnie niska": dict(price_per_person=150, price_total=300),
        "nierealnie wysoka": dict(price_per_person=60000, price_total=120000),
        "cena łączna": dict(price_total=3000),  # x0.5 bug pattern
        "dawno nie potwierdzona": dict(last_seen_at=NOW - timedelta(days=3)),
    }
    for expected, kw in cases.items():
        res = validate_offer(offer(**kw), now=NOW)
        assert not res.ok, expected
        assert any(expected in p for p in res.problems), (expected, res.problems)


def test_huge_drop_needs_second_import_to_confirm():
    changed = NOW - timedelta(hours=1)
    history = [ph(6000, NOW - timedelta(days=5)), ph(3000, changed)]
    first = validate_offer(offer(price_history=history, last_seen_at=changed), now=NOW)
    assert not first.ok and first.needs_confirmation
    confirmed = validate_offer(offer(price_history=history, last_seen_at=NOW), now=NOW)
    assert confirmed.ok


def _tracked(dep, curve_pct, start_days=200):
    """Offer seen from `start_days` before departure; price follows curve_pct by lead time."""
    base = 3000.0
    prices = []
    for lead, pct in curve_pct:
        when = datetime(dep.year, dep.month, dep.day, 12, tzinfo=UTC) - timedelta(days=lead)
        prices.append((when, base * (1 + pct / 100)))
    prices.sort()
    dep_dt = datetime(dep.year, dep.month, dep.day, tzinfo=UTC)
    return TrackedOffer(dep, dep_dt - timedelta(days=start_days), dep_dt - timedelta(days=1), prices)


def test_price_at_is_step_function():
    t = _tracked(date(2027, 7, 1), [(200, 0), (50, -10)])
    dep = datetime(2027, 7, 1, 12, tzinfo=UTC)
    assert price_at(t, dep - timedelta(days=100)) == 3000.0
    assert price_at(t, dep - timedelta(days=20)) == 2700.0
    assert price_at(t, dep - timedelta(days=300)) is None  # before we tracked it


def test_curve_says_wait_when_prices_drop_near_departure():
    tracked = [
        _tracked(date(2027, 7, 1) + timedelta(days=i), [(200, 0), (25, -8)]) for i in range(12)
    ]
    curve, usable = build_curve(tracked)
    assert usable == 12
    by = {c["bucket"]: c for c in curve}
    assert by["14–30 dni"]["relative_price_pct"] < by["60–90 dni"]["relative_price_pct"]
    rec = recommend(curve, usable, lead_days=80)
    assert rec["verdict"] == "wait"
    rec_late = recommend(curve, usable, lead_days=20)
    assert rec_late["verdict"] in ("stable", "buy_now")


def test_curve_says_buy_now_when_prices_rise():
    tracked = [
        _tracked(date(2027, 7, 1) + timedelta(days=i), [(200, 0), (40, 10)]) for i in range(12)
    ]
    curve, usable = build_curve(tracked)
    assert recommend(curve, usable, lead_days=80)["verdict"] == "buy_now"


def test_not_enough_history_is_said_honestly():
    tracked = [_tracked(date(2027, 7, 1), [(200, 0), (25, -8)])]
    curve, usable = build_curve(tracked)
    rec = recommend(curve, usable, lead_days=80)
    assert rec["verdict"] == "insufficient_data"
    assert "Za mało historii" in rec["message"]


def test_missing_later_history_is_not_a_buy_now():
    # tracked only from 200 to 40 days before departure: nothing known closer in
    tracked = []
    for i in range(12):
        t = _tracked(date(2027, 7, 1) + timedelta(days=i), [(200, 0), (80, -5)])
        t.last_seen_at = t.last_seen_at - timedelta(days=39)
        tracked.append(t)
    curve, usable = build_curve(tracked)
    assert recommend(curve, usable, lead_days=45)["verdict"] == "insufficient_data"
