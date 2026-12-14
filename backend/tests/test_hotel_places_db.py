"""hotel_places sync -> OSM lookup (fake) -> offers, and the search filters on top."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.hotels.osm import Airport, Beach, Route
from app.hotels.places import apply_to_offers, place_key, refresh_places, sync_places
from app.main import app
from app.models.hotel_place import HotelPlace
from app.models.offer import Offer


class FakeOsm:
    def __init__(self):
        self.calls = []

    async def beach(self, lat, lon):
        self.calls.append(("beach", lat, lon))
        return Beach(180, "Plaża Testowa")

    async def airports(self, lat, lon):
        self.calls.append(("airports", lat, lon))
        return [
            Airport("AAA", "Small", lat, lon + 0.1, False, 9.0),
            Airport("CCC", "Charter", lat, lon + 0.4, True, 36.0),
        ]

    async def drive(self, frm, to):
        self.calls.append(("drive", frm))
        return Route(42, 48.5, "osrm")

    async def find_hotel(self, name, near, cc):
        self.calls.append(("find", name))
        return (37.0, 22.0) if "Found" in name else None

    async def close(self):
        pass


@pytest.fixture
async def ctx(monkeypatch):
    monkeypatch.setattr("app.hotels.places.PAUSE_SECONDS", 0)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = "Hotelland" + "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:6])
    async with async_session_factory() as session:
        yield session, country
        await session.rollback()
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.execute(delete(HotelPlace).where(HotelPlace.country == country))
        await session.commit()


def _offer(country, hotel, *, provider="itaka", lat=None, lon=None, feats=None, airport=None, price=3000):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=40)
    return Offer(
        external_id=uuid.uuid4().hex, provider=provider, title=hotel, country=country, region="Peloponez",
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.0, departure_date=dep,
        return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice", adults=2, children=0,
        meal_type="all_inclusive", transport_type="flight", price_total=Decimal(price) * 2,
        price_per_person=Decimal(price), offer_url=f"https://www.itaka.pl/{uuid.uuid4().hex}",
        is_available=True, first_seen_at=now, last_seen_at=now,
        hotel_lat=lat, hotel_lon=lon, hotel_features=feats, hotel_tags=feats, arrival_airport=airport,
    )


async def test_sync_refresh_apply_and_filters(ctx):
    session, country = ctx
    session.add_all([
        _offer(country, "Sea  Resort", lat=36.0, lon=22.0, feats=["animacje_dzieci"], airport="CCC"),
        _offer(country, "sea resort", provider="tui", lat=36.0002, lon=22.0002, feats=["aquapark"], airport="CCC"),
        _offer(country, "Found Hotel", provider="rainbow", feats=["brodzik"]),
        _offer(country, "Lost Hotel", provider="rainbow", feats=["przy_plazy"]),
        _offer(country, "Sea Resort", provider="tui", lat=36.0, lon=22.0, airport="ZZZ"),
    ])
    await session.commit()

    assert await sync_places(session) >= 3
    await session.commit()
    places = {
        p.key: p for p in (await session.execute(select(HotelPlace).where(HotelPlace.country == country))).scalars()
    }
    sea = places[place_key("Sea Resort", country)]
    assert sea.features == ["aquapark", "animacje_dzieci"]  # union over agencies, UI order
    assert sea.coords_source == "agency" and sea.arrival_airport == "CCC"
    assert abs(sea.latitude - 36.0000667) < 1e-6  # mean of the agency pins

    osm = FakeOsm()
    stats = await refresh_places(session, limit=50, osm=osm)
    await session.commit()
    assert stats.get("ok", 0) >= 3
    await session.refresh(sea)
    assert (sea.beach_m, sea.beach_name) == (180, "Plaża Testowa")
    # the agency's arrival airport wins over the closer non-charter one
    assert (sea.airport_iata, sea.transfer_min, sea.transfer_source) == ("CCC", 42, "osrm")
    lost = places[place_key("Lost Hotel", country)]
    await session.refresh(lost)
    assert lost.coords_source == "none" and lost.beach_m is None
    found = places[place_key("Found Hotel", country)]
    await session.refresh(found)
    assert found.coords_source == "nominatim" and found.beach_m == 180

    # nothing left to look up: a second run does no OSM calls for these hotels
    osm2 = FakeOsm()
    await refresh_places(session, limit=50, osm=osm2)
    assert not [c for c in osm2.calls if c[0] == "find" and c[1] in ("Found Hotel", "Lost Hotel")]

    assert await apply_to_offers(session) >= 3  # "Lost Hotel" has nothing new
    await session.commit()
    rows = (await session.execute(select(Offer).where(Offer.country == country))).scalars().all()
    for o in rows:
        await session.refresh(o)
    by = {(o.hotel_name, o.provider): o for o in rows}
    assert by[("Sea  Resort", "itaka")].hotel_tags == ["aquapark", "animacje_dzieci"]
    assert by[("Sea  Resort", "itaka")].beach_m == 180
    assert by[("Sea  Resort", "itaka")].transfer_min == 42
    # flies to another airport than the one measured: no transfer time instead of a wrong one
    other = next(o for o in rows if o.arrival_airport == "ZZZ")
    assert other.transfer_min is None and other.beach_m == 180

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        async def names(**params):
            r = await c.get("/api/offers", params={"country": country, "page_size": 50, **params})
            assert r.status_code == 200, r.text
            return sorted(o["hotel_name"] for o in r.json()["offers"])

        assert await names(hotel_tag="aquapark") == ["Sea  Resort", "Sea Resort", "sea resort"]
        assert await names(hotel_tag=["aquapark", "brodzik"]) == []
        assert await names(hotel_tag="brodzik") == ["Found Hotel"]
        # measured 180 m, or unmeasured with the agency saying "przy plaży"
        assert await names(beach_max_m=200) == ["Found Hotel", "Lost Hotel", "Sea  Resort", "Sea Resort", "sea resort"]
        assert await names(beach_max_m=100) == []
        assert await names(transfer_max_min=30) == []
        assert len(await names(transfer_max_min=45)) == 3
        r = await c.get("/api/offers", params={"country": country, "sort_by": "beach_m"})
        assert r.status_code == 200 and r.json()["offers"][0]["beach_m"] == 180

        oid = by[("sea resort", "tui")].id
        info = (await c.get(f"/api/hotel-info/offer/{oid}")).json()
        assert info["beach_m"] == 180 and info["airport_iata"] == "CCC" and info["transfer_checked"]
        assert [f["label"] for f in info["features"]] == ["Aquapark", "Animacje dla dzieci"]

        r = await c.post("/api/search/parse", json={"query": f"{country} blisko plaży z aquaparkiem 2+2"})
        body = r.json()
        assert body["source"] == "rules"
        assert body["filters"]["plaza_do"] == 500 and body["filters"]["hotel"] == ["aquapark"]
        assert body["filters"]["dzieci"] == 2


async def test_moved_coords_reset_lookup(ctx):
    session, country = ctx
    o = _offer(country, "Mover", lat=36.0, lon=22.0)
    session.add(o)
    await session.commit()
    await sync_places(session)
    await refresh_places(session, limit=50, osm=FakeOsm())
    await session.commit()
    o.hotel_lat = 36.05  # ~5.5 km: agency fixed the pin
    await session.commit()
    await sync_places(session)
    await session.commit()
    p = (await session.execute(select(HotelPlace).where(HotelPlace.key == place_key("Mover", country)))).scalar_one()
    assert p.beach_checked_at is None and p.transfer_checked_at is None
