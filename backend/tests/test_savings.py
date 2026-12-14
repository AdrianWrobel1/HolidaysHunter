"""„Ile zaoszczędzę, jeśli zmienię warunki?” – real stored variants of the same hotel."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.savings import build_savings, find_savings
from app.main import app
from app.models.offer import Offer


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = f"Saveland-{uuid.uuid4().hex[:6]}"
    async with async_session_factory() as session:
        yield session, country
        await session.rollback()
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()


BASE_DAY = datetime.now(UTC).date() + timedelta(days=60)


def _o(country, price, *, shift=0, nights=7, city="Katowice", meal="all_inclusive", provider="itaka",
       hotel="Hotel Sol", seen_ago=timedelta(hours=1), adults=2, children=0, available=True):
    now = datetime.now(UTC)
    dep = BASE_DAY + timedelta(days=shift)
    people = adults + children
    return Offer(
        external_id=uuid.uuid4().hex, provider=provider, title=hotel, country=country, region="Wyspa",
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.5, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city=city,
        adults=adults, children=children, meal_type=meal, transport_type="flight",
        price_total=Decimal(price) * people, price_per_person=Decimal(price), is_available=available,
        offer_url="https://example.com/x", first_seen_at=now - timedelta(days=5), last_seen_at=now - seen_ago,
    )


def _kinds(result):
    return {o["kind"]: o for o in result["options"]}


def test_two_days_later_saves_and_is_explained():
    base = _o("X", 3000)
    later = _o("X", 2800, shift=2)
    far_later = _o("X", 2790, shift=9)  # 10 zł more is not worth a week: the closer day wins
    much_later = _o("X", 2300, shift=12)
    earlier = _o("X", 2950, shift=-1)
    res = build_savings(base, [later, far_later, earlier])
    opts = [o for o in res["options"] if o["kind"] == "date"]
    assert [o["offer"]["id"] for o in opts] == [str(later.id), str(earlier.id)]
    assert res["options"][0]["saving_per_person"] == 200
    assert res["options"][0]["saving_total"] == 400
    assert "razem 400 zł mniej za 2 osoby" in res["options"][0]["explain"]
    assert res["summary"].startswith("Najwięcej zaoszczędzisz: wylot 2 dni później")
    # a much bigger saving further away still wins
    res = build_savings(base, [later, far_later, much_later])
    assert res["options"][0]["offer"]["id"] == str(much_later.id)


def test_noise_below_threshold_is_ignored_and_says_no_better():
    base = _o("X", 3000)
    res = build_savings(base, [_o("X", 2990, shift=1), _o("X", 3100, shift=2)])
    assert res["options"] == []
    assert res["summary"].startswith("Lepiej nie będzie")


def test_airport_agency_board_and_upgrade():
    base = _o("X", 3000)
    airport = _o("X", 2700, city="Warszawa - Chopin")
    same_airport_other_spelling = _o("X", 2600, city="Katowice-Pyrzowice")  # same airport → agency? no: same provider
    agency = _o("X", 2900, provider="tui")
    hb = _o("X", 2500, meal="half_board")
    bb = _o("X", 2000, meal="bed_and_breakfast")
    res = build_savings(_o("X", 3000, meal="half_board"), [])
    assert res["options"] == []
    res = build_savings(base, [airport, agency, hb, bb, same_airport_other_spelling])
    k = _kinds(res)
    assert k["airport"]["offer"]["id"] == str(airport.id)
    assert "Warszawa" in k["airport"]["title"]
    assert k["agency"]["offer"]["id"] == str(agency.id)
    # smallest step down first, even though breakfasts are cheaper
    assert k["board"]["offer"]["id"] == str(hb.id)
    assert "koszty jedzenia" in k["board"]["explain"]

    upgrade = build_savings(_o("X", 2500, meal="half_board"), [_o("X", 2700, meal="all_inclusive"),
                                                              _o("X", 4000, meal="all_inclusive", shift=0, city="Gdańsk")])
    u = _kinds(upgrade)["upgrade"]
    assert u["saving_per_person"] == -200
    assert "za 200 zł więcej na osobę" in u["explain"]


def test_nights_only_when_a_night_is_cheaper():
    base = _o("X", 3500, nights=7)  # 500/night
    shorter_same_rate = _o("X", 2500, nights=5)  # 500/night: just a shorter holiday
    longer_cheaper_night = _o("X", 3600, nights=9)  # 400/night
    res = build_savings(base, [shorter_same_rate, longer_cheaper_night])
    k = _kinds(res)
    assert k["nights"]["offer"]["id"] == str(longer_cheaper_night.id)
    assert "noc wychodzi 400 zł zamiast 500 zł" in k["nights"]["explain"]
    assert k["nights"]["saving_per_person"] == -100  # costs more in total, shown as an extra, not a saving
    assert res["summary"].startswith("Lepiej nie będzie")


def test_combo_only_when_clearly_better():
    base = _o("X", 3000)
    later = _o("X", 2800, shift=2)
    combo = _o("X", 2400, shift=3, city="Wrocław", provider="tui")
    res = build_savings(base, [later, combo])
    assert res["options"][0]["kind"] == "combo"
    assert res["options"][0]["change_words"][0].startswith("wylot 3 dni później")
    small_combo = _o("X", 2780, shift=3, city="Wrocław")
    assert "combo" not in _kinds(build_savings(base, [later, small_combo]))


def test_date_strip_cheapest_agency_per_day_and_own_price_on_own_day():
    base = _o("X", 3000)
    res = build_savings(base, [
        _o("X", 2900, shift=1), _o("X", 2700, shift=1, provider="tui"),
        _o("X", 2950, provider="tui"),  # cheaper on the user's own day: an option, not the strip value
        _o("X", 2000, shift=1, nights=10),  # other length: not in the strip
        _o("X", 2500, shift=12),  # outside ±7 days
    ])
    strip = res["date_strip"]
    assert [(s["diff_per_person"], s["is_current"]) for s in strip] == [(0, True), (-300, False)]
    assert strip[1]["provider"] == "tui"


async def test_db_filters_party_freshness_and_availability(ctx):
    session, country = ctx
    base = _o(country, 3000)
    good = _o(country, 2700, shift=2)
    stale = _o(country, 2000, shift=1, seen_ago=timedelta(days=4))
    gone = _o(country, 2000, shift=3, available=False)
    other_party = _o(country, 1500, shift=2, children=1)
    other_hotel = _o(country, 1000, shift=2, hotel="Hotel Inny")
    session.add_all([base, good, stale, gone, other_party, other_hotel])
    await session.commit()
    res = await find_savings(session, base)
    assert res["compared"] == 1
    assert res["options"][0]["offer"]["id"] == str(good.id)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(f"/api/offers/{base.id}/savings")
        assert r.status_code == 200
        assert r.json()["options"][0]["saving_per_person"] == 300
        r = await client.get(f"/api/offers/{uuid.uuid4()}/savings")
        assert r.status_code == 404


def test_lower_board_never_leads_and_agency_grammar():
    base = _o("X", 3000)
    res = build_savings(base, [_o("X", 2000, meal="half_board"), _o("X", 2900, shift=1, provider="tui"),
                               _o("X", 2950, provider="grecos")])
    assert [o["kind"] for o in res["options"]] == ["date", "agency", "board"]
    assert res["summary"].startswith("Najwięcej zaoszczędzisz: wylot 1 dzień później")
    assert "w TUI" in res["options"][0]["explain"]
    assert "kupione w Grecosie zamiast w Itace" in res["options"][1]["explain"]


def test_board_change_at_other_agency_is_not_a_combo():
    base = _o("X", 3000)
    res = build_savings(base, [_o("X", 2000, meal="half_board", provider="tui")])
    assert [o["kind"] for o in res["options"]] == ["board"]


async def test_hotel_code_matches_only_within_one_agency(ctx):
    session, country = ctx
    base = _o(country, 3000)
    base.hotel_code = "123"
    same_agency = _o(country, 2800, shift=1, hotel="Hotel Sol (nowa nazwa)")
    same_agency.hotel_code = "123"
    other_agency_same_code = _o(country, 1500, shift=1, provider="anex", hotel="Zupelnie Inny")
    other_agency_same_code.hotel_code = "123"
    session.add_all([base, same_agency, other_agency_same_code])
    await session.commit()
    res = await find_savings(session, base)
    assert res["compared"] == 1
    assert res["options"][0]["offer"]["id"] == str(same_agency.id)
