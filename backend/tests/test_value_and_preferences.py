"""Offer card value, warnings, merged airports, start-wizard preferences and "Okazje dla Ciebie"."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete

from app.core.airports import canonical_airport, expand_airports, group_airports
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.service import rescore_countries
from app.deals.value import lowest_in_window, offer_value, offer_warnings
from app.main import app
from app.models.enrichment import AppSetting
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.travel_profile import TravelProfile
from app.services.app_settings_service import PREFERENCES_KEY
from app.services.scoring_service import offer_matches_profile

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)


# --- airports -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,canonical",
    [
        ("Warszawa", "Warszawa"),
        ("Warszawa - Chopin", "Warszawa"),
        ("Warszawa-Okęcie", "Warszawa"),
        ("Warszawa Chopin", "Warszawa"),
        ("Chopin", "Warszawa"),
        ("Warszawa-Modlin", "Warszawa-Modlin"),
        ("Katowice-Pyrzowice", "Katowice"),
        ("Kraków - Balice", "Kraków"),
        ("Gdańsk", "Gdańsk"),
        ("Łódź Lublinek", "Łódź"),
        ("Lublin", "Lublin"),
        ("Olsztyn-Mazury (Szymany)", "Olsztyn-Mazury"),
        ("Berlin  Brandenburg", "Berlin Brandenburg"),
    ],
)
def test_canonical_airport(raw, canonical):
    assert canonical_airport(raw) == canonical


def test_group_and_expand_airports():
    raw = ["Warszawa - Chopin", "Warszawa-Okęcie", "Warszawa Chopin", "Warszawa-Modlin", "Katowice"]
    groups = group_airports(raw)
    assert list(groups) == ["Katowice", "Warszawa", "Warszawa-Modlin"]
    assert groups["Warszawa"] == ["Warszawa - Chopin", "Warszawa Chopin", "Warszawa-Okęcie"]
    assert sorted(expand_airports(["Warszawa"], raw)) == groups["Warszawa"]
    # an old link with a provider spelling still works
    assert "Warszawa-Okęcie" in expand_airports(["Warszawa Chopin"], raw)
    assert expand_airports(["Warszawa-Modlin"], raw) == ["Warszawa-Modlin"]


# --- value + warnings -----------------------------------------------------------------------


def _point(days_ago, price):
    return SimpleNamespace(recorded_at=NOW - timedelta(days=days_ago), price_per_person=Decimal(price))


def test_value_numbers_and_proof():
    offer = SimpleNamespace(
        price_per_person=Decimal(840), duration_nights=7,
        deal_details={"discount_pct": 44.7, "market_ppn": 217.14, "comparables": 31, "confidence": "high"},
    )
    v = offer_value(offer, now=NOW, history=[_point(120, 1500), _point(30, 1200), _point(1, 840)])
    assert v["pct"] == 44.7
    assert v["usual_pp"] == 1520 and v["amount_pp"] == 680
    assert v["lowest_days"] == 90
    assert v["proof"] == "Zwykle 1 520 zł · najniżej w 90 dni"


def test_value_proof_without_history_or_market():
    offer = SimpleNamespace(
        price_per_person=Decimal(1000), duration_nights=5,
        deal_details={"discount_pct": 10.0, "market_ppn": 222.2, "comparables": 9, "confidence": "low"},
    )
    v = offer_value(offer, now=NOW, history=[_point(3, 1000)])
    assert v["lowest_days"] is None and v["proof"] == "Zwykle 1 111 zł · mediana 9 podobnych ofert"
    # short history: says how long we have tracked it, not "90 days"
    assert lowest_in_window([_point(20, 1100), _point(2, 1000)], 1000, NOW) == 20
    # current price is not the lowest
    assert lowest_in_window([_point(20, 900), _point(2, 1000)], 1000, NOW) is None
    # no market median: no value at all
    offer.deal_details = {"discount_pct": None, "comparables": 2}
    assert offer_value(offer, now=NOW, history=[]) is None


def test_warnings():
    offer = SimpleNamespace(
        outbound_time="02:05", return_time="14:30", meal_type="bed_and_breakfast",
        hotel_rating=Decimal("6.4"), deal_details={"discount_pct": 12, "confidence": "low", "comparables": 5},
    )
    codes = {w["code"]: w["label"] for w in offer_warnings(offer)}
    assert codes == {
        "night_flight": "Nocny wylot (02:05)",
        "no_board": "Tylko śniadania (BB)",
        "low_rating": "Niska ocena gości (6,4/10)",
        "few_comparables": "Mało podobnych ofert do porównania (5)",
    }
    clean = SimpleNamespace(outbound_time="10:00", return_time=None, meal_type="all_inclusive",
                            hotel_rating=8.7, deal_details={})
    assert offer_warnings(clean) == []


def test_tui_golden_page_has_flight_times():
    from tests.test_golden_pages import SOURCES, _html
    from app.models.enums import Provider

    src = SOURCES[Provider.TUI]
    offers = [o for o in (src.normalizer.normalize(r) for r in src.parse(_html(Provider.TUI))) if o]
    first = next(o for o in offers if o.departure_city == "Wrocław" and o.departure_date.isoformat() == "2026-09-08")
    # hand-checked on the saved page: Ryanair Sun RR7705 WRO 02:05, return BOJ 05:40
    assert (first.outbound_time, first.return_time) == ("02:05", "05:40")


def test_profile_matching_uses_airport_groups_and_value():
    offer = SimpleNamespace(
        country="Grecja", region=None, departure_city="Warszawa - Chopin", departure_date=NOW.date(),
        duration_nights=7, price_per_person=Decimal(2000), adults=2, children=0, hotel_stars=4,
        hotel_rating=Decimal("8.0"), meal_type="all_inclusive", provider="itaka", transport_type="flight",
        deal_details={"discount_pct": 18.0},
    )
    p = SimpleNamespace(
        is_active=True, countries=None, regions=None, departure_cities=["Warszawa"], date_from=None,
        date_to=None, duration_min=None, duration_max=None, budget_min=None, budget_max=None, adults=None,
        children=None, hotel_stars_min=None, meal_types=None, providers=None, transport_types=None,
        hotel_rating_min=None, min_value_pct=15,
    )
    assert offer_matches_profile(offer, p)
    p.min_value_pct = 20
    assert not offer_matches_profile(offer, p)
    p.min_value_pct, p.hotel_rating_min = None, 8.5
    assert not offer_matches_profile(offer, p)
    p.hotel_rating_min, p.departure_cities = None, ["Warszawa-Modlin"]
    assert not offer_matches_profile(offer, p)


# --- API against the test database ----------------------------------------------------------


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = "Valueland" + "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:6])
    async with async_session_factory() as session:
        await session.execute(delete(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
        await session.commit()
        yield session, country
        await session.rollback()
        await session.execute(delete(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
        await session.execute(delete(TravelProfile).where(TravelProfile.countries.any(country)))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()


def _offer(country, price, *, hotel, city="Warszawa - Chopin", seen_hours_ago=0.0):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=60)
    o = Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title=hotel, country=country, region="Wyspa",
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.5, departure_date=dep,
        return_date=dep + timedelta(days=7), duration_nights=7, departure_city=city, adults=2, children=0,
        meal_type="all_inclusive", transport_type="flight", price_total=Decimal(price) * 2,
        price_per_person=Decimal(price), offer_url=f"https://www.itaka.pl/{uuid.uuid4().hex}",
        is_available=True, first_seen_at=now - timedelta(days=10),
        last_seen_at=now - timedelta(hours=seen_hours_ago),
    )
    o.price_history = [PriceHistory(price_total=o.price_total, price_per_person=o.price_per_person)]
    return o


async def test_offers_api_value_airports_and_okazje(ctx):
    session, country = ctx
    market = [_offer(country, 3400 + i * 20, hotel=f"Hotel {i}", city="Warszawa-Okęcie") for i in range(20)]
    deal = _offer(country, 2700, hotel="Okazja Resort")
    stale = _offer(country, 2600, hotel="Stara Cena", seen_hours_ago=30)
    modlin = _offer(country, 2650, hotel="Modlin Beach", city="Warszawa-Modlin")
    session.add_all([*market, deal, stale, modlin])
    await session.commit()
    await rescore_countries(session, [country])
    await session.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/offers", params={"country": country, "sort_by": "value_pct", "sort_order": "desc"})
        assert r.status_code == 200, r.text
        offers = r.json()["offers"]
        top = next(o for o in offers if o["hotel_name"] == "Okazja Resort")
        assert top["departure_airport"] == "Warszawa" and top["last_seen_at"]
        assert top["value"]["pct"] > 15 and top["value"]["amount_pp"] > 500
        assert top["value"]["proof"].startswith("Zwykle ")

        # one airport chip covers both spellings, Modlin stays apart
        r = await client.get("/api/offers", params={"country": country, "departure_city": "Warszawa", "page_size": 100})
        names = {o["hotel_name"] for o in r.json()["offers"]}
        assert "Okazja Resort" in names and "Hotel 3" in names and "Modlin Beach" not in names
        r = await client.get("/api/offers/filters")
        body = r.json()
        assert "Warszawa" in body["departure_cities"] and "Warszawa - Chopin" not in body["departure_cities"]
        assert body["country_counts"][country] == 23

        r = await client.get("/api/offers", params={"country": country, "value_min": 15, "fresh_hours": 6})
        assert {o["hotel_name"] for o in r.json()["offers"]} == {"Okazja Resort", "Modlin Beach"}

        # no wizard yet
        r = await client.get("/api/settings/preferences")
        assert r.json()["onboarded"] is False and r.json()["min_value_pct"] == 15

        prefs = {
            "onboarded": True, "home_airports": ["Warszawa"], "budget_pp_max": 3000, "adults": 2,
            "children": 0, "countries": [country], "nights_min": 8, "nights_max": 6,
            "min_value_pct": 15, "max_price_age_hours": 6,
        }
        r = await client.put("/api/settings/preferences", json=prefs)
        assert r.status_code == 200 and (r.json()["nights_min"], r.json()["nights_max"]) == (6, 8)

        r = await client.get("/api/deals/for-me")
        assert r.status_code == 200, r.text
        body = r.json()
        # stale price locked out, Modlin is another airport, market offers over budget
        assert [x["offer"]["hotel_name"] for x in body["offers"]] == ["Okazja Resort"]
        assert body["matching_total"] == 1

        # saved search with a value threshold round-trips
        r = await client.post("/api/profiles", json={"name": "Zestaw", "countries": [country], "min_value_pct": 20,
                                                     "hotel_rating_min": 8})
        assert r.status_code == 201 and r.json()["min_value_pct"] == 20
