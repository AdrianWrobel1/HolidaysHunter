"""Deal map ("Mapa okazji"): aggregation per region/country, region detail, flight layer."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.main import app
from app.map.service import country_code
from app.models.flight import FlightFare
from app.models.offer import Offer

BASE = date.today() + timedelta(days=60)


def _offer(tag, *, hotel, country="Turcja", region="Alanya", price=3000, dep=BASE, nights=7,
           deal=None, discount=None, city="Katowice", seen_hours=1, meal="all_inclusive", ll=None):
    now = datetime.now(UTC)
    return Offer(
        external_id=f"{tag}-{uuid.uuid4().hex}", provider=tag, title=hotel, country=country,
        region=region, hotel_name=hotel, hotel_stars=4, hotel_rating=8.5, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city=city,
        adults=2, children=0, meal_type=meal, transport_type="flight",
        price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url="https://www.itaka.pl/x", is_available=True, first_seen_at=now,
        last_seen_at=now - timedelta(hours=seen_hours), deal_score=deal,
        deal_details={"discount_pct": discount} if discount is not None else None,
        hotel_lat=ll[0] if ll else None, hotel_lon=ll[1] if ll else None,
    )


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = "map" + uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        yield session, tag
        await session.rollback()
        await session.execute(delete(Offer).where(Offer.provider == tag))
        await session.execute(delete(FlightFare).where(FlightFare.origin == "SZY"))
        await session.commit()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def test_country_codes_cover_island_destinations():
    assert country_code("Wyspy Kanaryjskie") == "ES"
    assert country_code("Turcja") == "TR"
    assert country_code("Atlantyda") is None


async def test_destinations_aggregate_regions_and_countries(ctx):
    session, tag = ctx
    session.add_all([
        _offer(tag, hotel="Alanya Sun", price=2800, deal=82, discount=21.0, ll=(36.55, 32.0)),
        _offer(tag, hotel="Alanya Sun", price=3100, dep=BASE + timedelta(days=7), deal=60),
        _offer(tag, hotel="Alanya Beach", price=3500, deal=55, discount=-3.0),
        # same resort area spelled differently by another agency: one point on the map
        _offer(tag, hotel="Riwiera Palace", region="Turcja / Alanya", price=4000, deal=71),
        _offer(tag, hotel="Side Star", region="Side", price=2500),
        _offer(tag, hotel="Kreta Blue", country="Grecja", region="Kreta", price=3300, deal=90,
               discount=30.0),
        # filtered out: stale price, too expensive, other month
        _offer(tag, hotel="Old", price=1000, seen_hours=200),
        _offer(tag, hotel="Pricey", price=9000),
        _offer(tag, hotel="Later", price=1500, dep=BASE + timedelta(days=120)),
    ])
    await session.commit()
    params = {
        "providers": tag, "party": "custom", "adults": 2, "children": 0, "budget_pp": 5000,
        "date_from": BASE.isoformat(), "date_to": (BASE + timedelta(days=30)).isoformat(),
    }
    async with _client() as c:
        r = await c.get("/api/map/destinations", params=params)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_offers"] == 6
    countries = {c["name"]: c for c in data["countries"]}
    tr = countries["Turcja"]
    assert tr["iso2"] == "TR" and tr["offers"] == 5 and tr["hotels"] == 4
    assert tr["min_pp"] == 2500 and tr["best_score"] == 82 and tr["deals"] == 2
    assert tr["best"]["hotel_name"] == "Alanya Sun" and tr["best"]["discount_pct"] == 21.0
    assert tr["cheapest"]["hotel_name"] == "Side Star"
    assert tr["bounds"] is not None and tr["regions"] == 2

    regions = {g["name"]: g for g in data["regions"]}
    alanya = regions["Alanya"]
    assert set(alanya["names"]) == {"Alanya", "Turcja / Alanya"}
    assert alanya["offers"] == 4 and alanya["min_pp"] == 2800 and alanya["median_pp"] == 3300
    assert not alanya["approx"] and abs(alanya["lat"] - 36.54) < 0.01
    assert countries["Grecja"]["best_discount_pct"] == 30.0

    # Region detail: best offer per hotel, months ignore the date filter
    async with _client() as c:
        r = await c.get("/api/map/region", params={
            **params, "country": "Turcja", "regions": "|".join(alanya["names"]),
        })
    d = r.json()
    assert [h["hotel_name"] for h in d["hotels"]] == ["Alanya Sun", "Riwiera Palace", "Alanya Beach"]
    assert d["hotels"][0]["variants"] == 2 and d["hotels"][0]["min_pp"] == 2800
    assert (d["hotels"][0]["lat"], d["hotels"][0]["lon"]) == (36.55, 32.0)
    assert d["hotels"][1]["lat"] is None and d["hotels_total"] == 3
    assert d["summary"]["offers"] == 4
    assert [a["airport"] for a in d["airports"]] == ["Katowice"]
    assert len(d["months"]) >= 1


async def test_flight_layer_cheapest_per_destination(ctx, monkeypatch):
    session, _ = ctx
    from app.flights import places

    monkeypatch.setitem(places._cache, "HRG", places.Place("HRG", "Hurghada", "EG", "Egipt", 27.2, 33.8))
    now = datetime.now(UTC)

    def fare(dest, price, nights=7, dep=BASE):
        return FlightFare(
            origin="SZY", destination=dest, depart_date=dep, return_date=dep + timedelta(days=nights),
            trip_days=nights, price=Decimal(price), transfers=0, observed_on=now.date(),
            observed_at=now, source="collect", variant="any",
        )

    session.add_all([fare("HRG", 1500), fare("HRG", 1200, dep=BASE + timedelta(days=1)),
                     fare("HRG", 700, nights=21), fare("ZZZ", 300)])
    await session.commit()
    async with _client() as c:
        r = await c.get("/api/map/flights", params={"origins": "SZY", "nights_min": 5, "nights_max": 10})
    data = r.json()
    assert data["origins"] == ["SZY"]
    assert [(i["destination"], i["price"]) for i in data["items"]] == [("HRG", 1200.0)]
    assert data["items"][0]["lat"] == 27.2 and data["unplaced"] == 1
    async with _client() as c:
        r = await c.get("/api/map/flights", params={"origins": "all", "nights_min": 5, "nights_max": 10})
    assert "SZY" in r.json()["origins"] and "WAW" in r.json()["origins"]


async def test_custom_party_includes_family_priced_offers(ctx):
    session, tag = ctx
    default = _offer(tag, hotel="Fam Default", price=3000)
    default.adults, default.children = 2, 1
    family = _offer(tag, hotel="Fam Exact", price=3200)
    family.adults, family.children, family.party_key = 2, 1, "2+1:7"
    other = _offer(tag, hotel="Fam Other", price=2000)
    other.adults, other.children, other.party_key = 2, 2, "2+2:4,9"
    session.add_all([default, family, other])
    await session.commit()
    async with _client() as c:
        r = await c.get("/api/map/destinations", params={
            "providers": tag, "party": "custom", "adults": 2, "children": 1,
        })
    data = r.json()
    assert data["total_offers"] == 2 and data["countries"][0]["min_pp"] == 3000


async def test_single_adult_profile_sees_its_own_prices(ctx):
    from app.core.party import Party
    from app.map.service import MapFilters, load_rows

    session, tag = ctx
    solo = _offer(tag, hotel="Solo", price=4000)
    solo.adults, solo.party_key = 1, "1+0"
    session.add_all([solo, _offer(tag, hotel="Pair", price=2500)])
    await session.commit()
    rows = await load_rows(session, MapFilters(adults=1, children=0, providers=[tag]), Party(adults=1))
    assert [r.hotel_name for r in rows] == ["Solo"]
