"""Profile preferences, blacklist, hotel page, watched hotels, calendar and "back in stock"."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.main import app
from app.models.enrichment import AppSetting
from app.models.offer import Offer
from app.services.app_settings_service import PREFERENCES_KEY, UserPreferences
from app.services.personal_service import (
    BLACKLIST_KEY,
    REAPPEARED_KEY,
    WATCHED_HOTELS_KEY,
    Blacklist,
    HotelRef,
    load_reappeared,
    remember_reappeared,
)

KEYS = [PREFERENCES_KEY, BLACKLIST_KEY, WATCHED_HOTELS_KEY, REAPPEARED_KEY]


def test_preferences_profile_fields_and_old_payload():
    # answers saved before the profile page still load
    old = UserPreferences.model_validate({"onboarded": True, "adults": 2, "children": 0})
    assert old.weather.air_min == 24 and old.flights.transfer_hours == 1.5 and old.child_ages == []
    p = UserPreferences.model_validate(
        {"children": 1, "child_ages": [5, 9], "weather": {"air_min": 31, "air_max": 25, "heat_tolerance": "low"}}
    )
    assert p.child_ages == [5]  # children is the source of truth
    assert (p.weather.air_min, p.weather.air_max) == (25, 31)
    with pytest.raises(ValueError):
        UserPreferences.model_validate({"weather": {"heat_tolerance": "extreme"}})


def test_blacklist_hides_python_twin():
    bl = Blacklist(countries=["Bułgaria"], hotels=[HotelRef(name="  Sunny  BEACH ", country="Grecja")])
    o = type("O", (), dict(id=uuid.uuid4(), country="Grecja", region=None, provider="tui", hotel_name="Sunny Beach"))
    assert bl.hides(o)
    o.hotel_name = "Other"
    assert not bl.hides(o)
    o.country = "Bułgaria"
    assert bl.hides(o)


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = "Personland" + "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:6])
    async with async_session_factory() as session:
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.commit()
        yield session, country
        await session.rollback()
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()


def _offer(country, price, *, hotel, city="Katowice", days=40, nights=7, provider="itaka", region="Kreta", available=True):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=days)
    return Offer(
        external_id=uuid.uuid4().hex, provider=provider, title=hotel, country=country, region=region,
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.0, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city=city, adults=2, children=0,
        meal_type="all_inclusive", transport_type="flight", price_total=Decimal(price) * 2,
        price_per_person=Decimal(price), offer_url=f"https://www.itaka.pl/{uuid.uuid4().hex}",
        is_available=available, first_seen_at=now, last_seen_at=now,
    )


async def test_blacklist_hotel_page_calendar_watch(ctx):
    session, country = ctx
    a1 = _offer(country, 3000, hotel="Sea View", city="Katowice-Pyrzowice", days=40)
    a2 = _offer(country, 2800, hotel="sea view ", city="Katowice", days=40, provider="tui")
    a3 = _offer(country, 3300, hotel="Sea View", city="Warszawa - Chopin", days=47, nights=10)
    gone = _offer(country, 2500, hotel="Sea View", days=54, available=False)
    other = _offer(country, 2000, hotel="Cheap Inn", region="Rodos", days=40)
    session.add_all([a1, a2, a3, gone, other])
    await session.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # hotel page: both agencies' spellings of one hotel, only bookable offers listed
        r = await client.get("/api/hotels", params={"name": "Sea View", "country": country})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["hotel"]["available"] == 3 and body["hotel"]["unavailable"] == 1
        assert body["hotel"]["providers"] == ["itaka", "tui"]
        assert body["hotel"]["airports"] == ["Katowice", "Warszawa"]
        assert body["hotel"]["min_pp"] == 2800
        kat = next(c for c in body["calendar"] if c["airport"] == "Katowice")
        assert kat["min_pp"] == 2800 and kat["count"] == 2 and kat["offer_id"] == str(a2.id)
        assert (await client.get("/api/hotels", params={"name": "Nope", "country": country})).status_code == 404

        # calendar across hotels
        r = await client.get("/api/calendar", params={"country": country})
        cal = r.json()
        assert cal["airports"] == ["Katowice", "Warszawa"]
        first = next(c for c in cal["cells"] if c["airport"] == "Katowice")
        assert first["hotel_name"] == "Cheap Inn" and first["min_pp"] == 2000 and first["count"] == 3
        r = await client.get("/api/calendar", params={"country": country, "departure_city": "Warszawa"})
        assert {c["airport"] for c in r.json()["cells"]} == {"Warszawa"}

        # blacklist a region and a hotel: hidden in search and calendar, can be bypassed
        r = await client.post("/api/settings/blacklist/add", json={"kind": "region", "value": "Rodos"})
        assert r.json()["regions"] == ["Rodos"]
        r = await client.post("/api/settings/blacklist/add", json={"kind": "hotel", "value": "SEA VIEW", "country": country})
        assert r.status_code == 200
        r = await client.get("/api/offers", params={"country": country})
        assert r.json()["total"] == 0
        r = await client.get("/api/offers", params={"country": country, "hide_blacklisted": "false"})
        assert r.json()["total"] == 4
        assert (await client.get("/api/calendar", params={"country": country})).json()["cells"] == []
        assert (await client.get("/api/hotels", params={"name": "Sea View", "country": country})).json()["hotel"]["blacklisted"]
        r = await client.put("/api/settings/blacklist", json={})
        assert r.json()["hotels"] == []

        # total budget for the whole party (price_total)
        r = await client.get("/api/offers", params={"country": country, "price_total_max": 5600})
        assert {o["id"] for o in r.json()["offers"]} == {str(a2.id), str(other.id)}

        # watch a hotel; it sells out, then comes back
        r = await client.post("/api/hotels/watched", json={"name": "Sea View", "country": country, "target_pp": 2900})
        assert r.status_code == 201
        w = r.json()[0]
        assert w["available"] == 3 and w["cheapest"]["id"] == str(a2.id) and w["below_target"]
        for o in (a1, a2, a3):
            o.is_available = False
        await session.commit()
        w = (await client.get("/api/hotels/watched")).json()[0]
        assert w["sold_out"] and not w["back_in_stock"]
        gone.is_available = True
        await session.commit()
        w = (await client.get("/api/hotels/watched")).json()[0]
        assert w["back_in_stock"] and w["available"] == 1 and w["below_target"]
        r = await client.delete("/api/hotels/watched", params={"name": "sea view", "country": country})
        assert r.status_code == 204
        assert (await client.get("/api/hotels/watched")).json() == []


async def test_for_me_uses_blacklist_and_total_budget(ctx):
    session, country = ctx
    session.add(_offer(country, 3000, hotel="X"))
    await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        prefs = {"onboarded": True, "countries": [country], "budget_total_max": 5000, "min_value_pct": 0}
        assert (await client.put("/api/settings/preferences", json=prefs)).status_code == 200
        assert (await client.get("/api/deals/for-me")).json()["matching_total"] == 0
        prefs["budget_total_max"] = 7000
        await client.put("/api/settings/preferences", json=prefs)
        assert (await client.get("/api/deals/for-me")).json()["matching_total"] == 1
        await client.post("/api/settings/blacklist/add", json={"kind": "country", "value": country})
        assert (await client.get("/api/deals/for-me")).json()["matching_total"] == 0


async def test_remember_reappeared(ctx):
    session, country = ctx
    o = _offer(country, 1000, hotel="Back")
    session.add(o)
    await session.commit()
    old = datetime.now(UTC) - timedelta(days=30)
    await remember_reappeared(session, [type("X", (), {"id": "stale"})()], now=old)
    await remember_reappeared(session, [o])
    await session.commit()
    data = await load_reappeared(session)
    assert str(o.id) in data and "stale" not in data
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert str(o.id) in (await client.get("/api/offers-back")).json()


async def test_reappeared_expires_on_read(ctx):
    session, _ = ctx
    old = datetime.now(UTC) - timedelta(days=20)
    await remember_reappeared(session, [type("X", (), {"id": "old"})()], now=old)
    await session.commit()
    assert "old" not in await load_reappeared(session)


async def test_last_minute_blacklist_before_limit(ctx):
    session, country = ctx
    blocked = [_offer(country, 900 + i, hotel=f"Blocked {i}", days=5, provider="tui") for i in range(3)]
    allowed = _offer(country, 2500, hotel="Allowed", days=6, provider="itaka")
    session.add_all([*blocked, allowed])
    await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post("/api/settings/blacklist/add", json={"kind": "provider", "value": "tui"})
        r = await client.get("/api/deals/last-minute", params={"country": country, "limit": 1})
        assert r.status_code == 200, r.text
        names = [x["offer"]["hotel_name"] for x in r.json()]
        assert names == ["Allowed"]


async def test_hotel_whitespace_and_night_flights(ctx):
    session, country = ctx
    day = _offer(country, 3000, hotel="Sunny  Beach")
    day.outbound_time, day.return_time = "09:00", "15:00"
    night = _offer(country, 2900, hotel="Night Owl")
    night.outbound_time, night.return_time = "23:30", "12:00"
    session.add_all([day, night])
    await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/hotels", params={"name": "sunny beach", "country": country})
        assert r.status_code == 200 and r.json()["hotel"]["available"] == 1
        prefs = {"onboarded": True, "countries": [country], "min_value_pct": 0, "flights": {"avoid_night_flights": True}}
        await client.put("/api/settings/preferences", json=prefs)
        assert (await client.get("/api/deals/for-me")).json()["matching_total"] == 1
        await client.post("/api/settings/blacklist/add", json={"kind": "hotel", "value": "Sunny Beach", "country": country})
        assert (await client.get("/api/deals/for-me")).json()["matching_total"] == 0


async def test_blacklist_add_concurrent(ctx):
    import asyncio

    session, country = ctx
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await asyncio.gather(
            *[client.post("/api/settings/blacklist/add", json={"kind": "hotel", "value": f"H{i}", "country": country}) for i in range(5)]
        )
        r = await client.get("/api/settings/blacklist")
        assert sorted(h["name"] for h in r.json()["hotels"]) == [f"H{i}" for i in range(5)]
