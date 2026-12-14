"""Hotele tab: hotel ranking, score parts, warnings and rating history."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.hotels import ranking
from app.hotels.ranking import HotelRank, SourceRating, rating_trends, score_hotels, snapshot_ratings
from app.main import app
from app.models.hotel_rating import HotelRatingSnapshot
from app.models.offer import Offer

BASE = date.today() + timedelta(days=45)


def _hotel(name, *, country="Turcja", region="Alanya", stars=4, ppn=400.0, rating=None, count=None,
           cats=None, beach=None, transfer=None, deal=None, offers=20, providers=("itaka",), tags=()):
    h = HotelRank(
        key=name.lower(), country=country, name=name, region=region, city=None, stars=stars, image_url=None,
        providers=list(providers), meals=["all_inclusive"], offers=offers, min_pp=ppn * 7 * 0.9,
        median_pp=ppn * 7, median_ppn=ppn, best_deal=deal, hot_deals=0, beach_m=beach,
        transfer_min=transfer, tags=list(tags),
    )
    if rating is not None:
        h.ratings = [SourceRating("itaka", rating, count, None, cats or {})]
    return h


def test_reviews_dominate_and_few_reviews_are_pulled_to_the_middle():
    peers = [_hotel(f"Peer {i}") for i in range(5)]
    great = _hotel("Great", rating=9.2, count=800)
    lucky = _hotel("Lucky", rating=9.9, count=3)
    unknown = _hotel("Unknown")
    hotels = score_hotels(peers + [great, lucky, unknown])
    assert hotels[0].name == "Great"
    assert great.score > lucky.score > 0
    assert "zaledwie 3" in lucky.parts["guests"]["why"]
    assert any(w["code"] == "few_reviews" for w in lucky.warnings)
    assert any(w["code"] == "no_reviews" for w in unknown.warnings)
    assert great.rank_country == 1 and great.rank_region == 1


def test_value_compares_with_same_stars_in_country():
    peers = [_hotel(f"P{i}", ppn=400) for i in range(5)]
    cheap = _hotel("Cheap", ppn=280, rating=8.5, count=200)
    dear = _hotel("Dear", ppn=540, rating=8.5, count=200)
    score_hotels(peers + [cheap, dear])
    assert cheap.parts["value"]["score"] > 80
    other_stars = _hotel("Five", stars=5, ppn=900)
    score_hotels(peers + [other_stars])
    assert "value" not in other_stars.parts  # no 5-star peers: not compared with 4-star hotels
    assert "taniej" in cheap.parts["value"]["why"] and "4★" in cheap.parts["value"]["why"]
    assert dear.parts["value"]["score"] < 20
    assert cheap.score > dear.score


def test_missing_parts_are_left_out_not_zeroed():
    lonely = _hotel("Lonely", country="Kuba", rating=8.0, count=100)
    score_hotels([lonely])
    keys = {p["key"] for p in lonely.as_dict()["parts"]}
    assert keys == {"guests", "choice"}  # no peers, no deal, no location data


def test_location_and_warnings():
    near = _hotel("Near", beach=120, transfer=30, rating=8.0, count=100, cats={"foodService": 6.4, "beach": 9.1})
    far = _hotel("Far", beach=2600, transfer=140)
    score_hotels([near, far])
    assert near.parts["location"]["score"] > far.parts["location"]["score"]
    codes = {w["code"] for w in near.warnings}
    assert "weak_foodService" in codes
    assert any("Plaża 9,1" in g for g in near.highlights)
    far_codes = {w["code"] for w in far.warnings}
    assert {"far_beach", "long_transfer"} <= far_codes


def test_rating_trend_detects_drop_and_recent_average():
    today = date(2026, 12, 14)
    rows = [("itaka", date(2026, 6, 1), 8.8, 400), ("itaka", date(2026, 12, 1), 8.4, 600)]
    (t,) = rating_trends(rows, today)
    assert t.delta == -0.4 and t.dropping
    assert t.recent_count == 200 and t.recent_avg == 7.6  # (8.4*600 - 8.8*400) / 200
    # 20 new reviews on top of 2000: too imprecise to show their average
    (t2,) = rating_trends([("tui", date(2026, 6, 1), 8.0, 2000), ("tui", date(2026, 12, 1), 8.0, 2020)], today)
    assert t2.recent_avg is None and not t2.dropping


def _offer(tag, *, hotel, price=3000, rating=8.6, count=300, deal=None, seen_hours=1, beach=None, source=None,
           meal="all_inclusive", provider=None):
    now = datetime.now(UTC)
    return Offer(
        external_id=f"{tag}-{uuid.uuid4().hex}", provider=provider or tag, title=hotel, country="Hotelandia",
        region="Zatoka", hotel_name=hotel, hotel_stars=4, hotel_rating=rating, review_count=count,
        review_source=source, departure_date=BASE, return_date=BASE + timedelta(days=7), duration_nights=7,
        departure_city="Katowice", adults=2, children=0, meal_type=meal, transport_type="flight",
        price_total=Decimal(price) * 2, price_per_person=Decimal(price), offer_url="https://www.itaka.pl/x",
        is_available=True, first_seen_at=now, last_seen_at=now - timedelta(hours=seen_hours), deal_score=deal,
        beach_m=beach, hotel_tags=["brodzik"] if beach else None,
    )


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = "hr" + uuid.uuid4().hex[:8]
    ranking.clear_cache()
    async with async_session_factory() as session:
        yield session, tag
        await session.rollback()
        await session.execute(delete(Offer).where(Offer.country == "Hotelandia"))
        await session.execute(delete(HotelRatingSnapshot).where(HotelRatingSnapshot.country == "Hotelandia"))
        await session.commit()
    ranking.clear_cache()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_ranking_api_groups_agencies_and_explains(ctx):
    session, tag = ctx
    session.add_all([
        _offer(tag, hotel="Sun Palace", price=2800, deal=80, beach=150),
        _offer(tag, hotel="sun  palace ", price=3100),
        _offer(tag, hotel="Grey Inn", price=2500, rating=6.2, count=40),
        _offer(tag, hotel="Grey Inn", price=2600, rating=7.9, count=50, source="tripadvisor"),
    ])
    await session.commit()
    async with _client() as c:
        r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia"})
        assert r.status_code == 200
        body = r.json()
        names = [i["name"] for i in body["items"]]
        assert len(names) == 2 and names[0].lower().startswith("sun")
        top = body["items"][0]
        assert top["offers"] == 2 and top["rank_country"] == 1 and top["score_label"]
        assert {p["key"] for p in top["parts"]} >= {"guests", "deal", "location", "choice"}
        assert any(cn["country"] == "Hotelandia" for cn in body["countries"])
        assert body["regions"] == [{"region": "Zatoka", "hotels": 2}]

        r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia", "kids": "true"})
        assert [i["name"].lower().split()[0] for i in r.json()["items"]] == ["sun"]
        r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia", "sort": "price"})
        assert r.json()["items"][0]["name"] == "Grey Inn"

        r = await c.get("/api/hotel-ranking/hotel", params={"name": "Grey Inn", "country": "Hotelandia"})
        assert r.status_code == 200
        d = r.json()
        assert d["hotel"]["rank_country"] == 2 and d["country_size"] == 2
        assert any(w["code"] == "sources_disagree" for w in d["hotel"]["warnings"])
        assert len(d["hotel"]["sources"]) == 2
        r = await c.get("/api/hotel-ranking/hotel", params={"name": "Nope", "country": "Hotelandia"})
        assert r.status_code == 404


async def test_snapshot_stores_only_changes(ctx):
    session, tag = ctx
    session.add(_offer(tag, hotel="Snap Hotel", rating=8.8, count=400))
    await session.commit()
    today = date.today()
    first = await snapshot_ratings(session, today - timedelta(days=30))
    again = await snapshot_ratings(session, today - timedelta(days=29))
    assert first["stored"] >= 1 and again["stored"] == 0
    session.add(_offer(tag, hotel="Snap Hotel", rating=8.3, count=600, seen_hours=0))
    await session.commit()
    await snapshot_ratings(session, today)
    ranking.clear_cache()
    async with _client() as c:
        d = (await c.get("/api/hotel-ranking/hotel", params={"name": "Snap Hotel", "country": "Hotelandia"})).json()
    assert d["hotel"]["rating_dropping"] is True
    assert any(w["code"] == "rating_drop" for w in d["hotel"]["warnings"])



async def test_meal_filter_uses_that_boards_price_and_blacklist_applies_first(ctx):
    session, tag = ctx
    other = tag + "x"
    session.add_all([
        _offer(tag, hotel="Mixed Board", price=2000, meal="room_only"),
        _offer(tag, hotel="Mixed Board", price=5000),
        _offer(other, hotel="Hidden Agency Only", price=1500),
    ])
    await session.commit()
    async with _client() as c:
        old = (await c.get("/api/settings/blacklist")).json()
        try:
            r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia", "meal": "all_inclusive", "max_pp": 3000})
            assert [i["name"] for i in r.json()["items"]] == ["Hidden Agency Only"]
            r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia", "meal": "all_inclusive"})
            prices = {i["name"]: i["min_pp"] for i in r.json()["items"]}
            assert prices["Mixed Board"] == 5000

            assert (await c.put("/api/settings/blacklist", json={**old, "providers": [other]})).status_code == 200
            r = await c.get("/api/hotel-ranking", params={"country": "Hotelandia"})
            assert [i["name"] for i in r.json()["items"]] == ["Mixed Board"]
            d = (await c.get("/api/hotel-ranking/hotel", params={"name": "Mixed Board", "country": "Hotelandia"})).json()
            assert all(n["name"] != "Hidden Agency Only" for n in d["neighbours"] + d["cheaper_better"])
            hidden = (await c.get("/api/hotel-ranking/hotel", params={"name": "Hidden Agency Only", "country": "Hotelandia"})).json()
            assert hidden["hotel"]["rank_country"] <= hidden["country_size"] == 2
        finally:
            await c.put("/api/settings/blacklist", json=old)
