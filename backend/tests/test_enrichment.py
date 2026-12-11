"""Offer enrichments: reviews from real pages, trip cost rules, weather normals, API."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.enrichment.locations import destination_key, fold, resolve_location
from app.enrichment.reviews import build_review_summary, hotel_key
from app.enrichment.trip_cost import AirportCost, TripCostSettings, calculate_trip_cost
from app.enrichment.weather import compute_normals, summarize_trip, trip_weather
from app.main import app
from app.models.offer import Offer
from app.providers.itaka.normalizer import ItakaNormalizer
from app.providers.itaka.provider import parse_itaka_html
from app.providers.rainbow.normalizer import RainbowNormalizer
from app.providers.rainbow.provider import parse_rainbow_html
from app.providers.tui.normalizer import TuiNormalizer
from app.providers.tui.provider import parse_tui_html
from app.providers.wakacje_pl.normalizer import WakacjePlNormalizer
from app.providers.wakacje_pl.provider import parse_wakacje_html
from tests.enrichment_fakes import FakeWeb

PAGES = Path(__file__).resolve().parent.parent / "analysis_results"
RATES = {"EUR": 4.2, "USD": 3.6, "source": "test"}


def _normalized(page, parse, normalizer):
    raws = parse((PAGES / page).read_text(encoding="utf-8"))
    return [o for o in (normalizer.normalize(dict(r)) for r in raws) if o]


# ---------------------------------------------------------------- reviews from real pages


def test_itaka_review_categories_from_saved_page():
    offers = _normalized("itaka/page.html", parse_itaka_html, ItakaNormalizer())
    # Page: "customersRating":4.9,"positiveReviewsPercentage":88,"reviewsNumber":1526,
    # room 4.1, foodService 4.9 ... (6-point scale) for Crystal Paraiso Aqua Collection.
    crystal = next(o for o in offers if o.hotel_name == "Crystal Paraiso Aqua Collection")
    assert crystal.review_source == "itaka"
    assert crystal.review_count == 1526
    assert crystal.review_details["positive_pct"] == 88
    assert crystal.review_details["categories"]["room"] == pytest.approx(6.8)  # 4.1/6*10
    assert crystal.review_details["categories"]["foodService"] == pytest.approx(8.2)
    assert len(crystal.review_details["categories"]) == 9


def test_review_counts_from_other_saved_pages():
    wak = _normalized("wakacje.pl/page.html", parse_wakacje_html, WakacjePlNormalizer())
    side = next(o for o in wak if o.hotel_name == "Club Side Coast")
    assert (side.review_count, side.review_source) == (518, "wakacje_pl")  # "518 opinii"

    tui = _normalized("tui_correct/page.html", parse_tui_html, TuiNormalizer())
    assert any(o.review_source == "tripadvisor" and o.review_count for o in tui)

    rainbow = _normalized("rainbow/page.html", parse_rainbow_html, RainbowNormalizer())
    for o in rainbow:
        # Rainbow hides ratings it doesn't trust (CzyPokazywac=false): no count either.
        assert (o.review_count is None) == (o.hotel_rating is None)


def _offer_ns(**kw):
    base = dict(
        id=uuid.uuid4(), provider="itaka", review_source="itaka", hotel_rating=8.0,
        review_count=100, review_details=None, last_seen_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_review_summary_pros_cons_and_weighting():
    itaka = _offer_ns(hotel_rating=8.2, review_count=1526, review_details={
        "positive_pct": 94,
        "categories": {"room": 6.8, "foodService": 8.2, "beach": 8.7, "staff": 8.0},
    })
    wak = _offer_ns(provider="wakacje_pl", review_source="wakacje_pl", hotel_rating=7.2, review_count=518)
    old_itaka = _offer_ns(hotel_rating=3.0, last_seen_at=datetime(2025, 1, 1, tzinfo=UTC))
    s = build_review_summary([itaka, wak, old_itaka])
    assert s["has_data"]
    assert [src["source"] for src in s["sources"]] == ["itaka", "wakacje_pl"]
    assert s["review_count"] == 2044
    assert s["rating"] == round((8.2 * 1526 + 7.2 * 518) / 2044, 1)
    assert "94% pozytywnych opinii (ITAKA)" in s["pros"]
    assert "Plaża: 8.7/10" in s["pros"]
    assert any(c.startswith("Pokoje: 6.8/10") for c in s["cons"])
    assert s["note"] is None


def test_review_summary_without_data_says_so():
    s = build_review_summary([_offer_ns(hotel_rating=None)])
    assert not s["has_data"] and s["pros"] == [] and s["cons"] == []


def test_review_summary_few_reviews_and_disagreement():
    a = _offer_ns(hotel_rating=9.0, review_count=5)
    b = _offer_ns(provider="rainbow", review_source="rainbow", hotel_rating=6.0, review_count=4)
    s = build_review_summary([a, b])
    assert any("Mało opinii (9)" in c for c in s["cons"])
    assert any("różnią" in c for c in s["cons"])
    assert s["note"]  # no category scores for this hotel


def test_hotel_key_matches_renamed_hotels():
    assert hotel_key("Sentido Akassia Beach (ex. LTI Akassia Beach)") == hotel_key("SENTIDO Akassia Beach")
    assert hotel_key("Hotel Słoneczny") == "sloneczny"


# ---------------------------------------------------------------- trip cost


def _trip(**kw):
    base = dict(
        adults=2, children=0, duration_nights=7, departure_date=date(2027, 7, 1),
        return_date=date(2027, 7, 8), country="Grecja", region="Kreta", city=None,
        departure_city="Katowice", hotel_stars=4.0, price_total=Decimal("6000.00"),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_trip_cost_greece_fee_and_airport():
    settings = TripCostSettings(airports={"Katowice": AirportCost(
        transport_round_trip_pln=120, parking_per_day_pln=25)})
    r = calculate_trip_cost(_trip(), settings, RATES)
    items = {i["key"]: i for i in r["items"]}
    assert items["airport_transport"]["amount_pln"] == 120
    assert items["parking"]["amount_pln"] == 25 * 8  # 1-8 July, car stands 8 days
    assert items["tips"]["amount_pln"] == 10 * 2 * 7
    assert items["local_tax"]["amount_pln"] == pytest.approx(7 * 10 * 4.2)  # 4*, high season, 1 room
    assert "visa" not in items
    assert r["total"] == pytest.approx(6000 + 120 + 200 + 140 + 294)
    assert r["total_per_person"] == pytest.approx(r["total"] / 2)
    assert r["warnings"] == []


def test_trip_cost_greece_low_season_unknown_stars():
    r = calculate_trip_cost(
        _trip(departure_date=date(2027, 1, 10), return_date=date(2027, 1, 14), duration_nights=4,
              hotel_stars=None, adults=3),
        TripCostSettings(include_local_taxes=True), RATES,
    )
    fee = next(i for i in r["items"] if i["key"] == "local_tax")
    assert fee["amount_pln"] == pytest.approx(4 * 1.5 * 2 * 4.2)  # 3* rate, 2 rooms for 3 adults
    assert "nieznana" in fee["note"]
    assert any("Katowice" in w for w in r["warnings"])  # airport not configured


def test_trip_cost_egypt_visa_and_sinai():
    settings = TripCostSettings()
    hurghada = calculate_trip_cost(_trip(country="Egipt", region="Hurghada", children=1), settings, RATES)
    visa = next(i for i in hurghada["items"] if i["key"] == "visa")
    assert visa["amount_pln"] == pytest.approx(30 * 3 * 3.6)
    tips = next(i for i in hurghada["items"] if i["key"] == "tips")
    assert tips["amount_pln"] == 20 * 2 * 7  # Egypt default, adults only

    sharm = calculate_trip_cost(_trip(country="Egipt", region="Sharm El Sheikh"), settings, RATES)
    assert not any(i["key"] == "visa" for i in sharm["items"])
    assert any("Sinai only" in w for w in sharm["warnings"])


# ---------------------------------------------------------------- weather


def _archive_and_marine(fake: FakeWeb):
    def get(host, **params):
        req = httpx.Request("GET", f"https://{host}/x", params=params)
        return fake.handler(req).json()
    archive = get("archive-api.open-meteo.com", start_date="2021-01-01", end_date="2025-12-31")
    marine = get("marine-api.open-meteo.com", start_date="2023-01-01", end_date="2025-12-31")
    return archive, marine


def test_compute_normals_and_trip_summary():
    archive, marine = _archive_and_marine(FakeWeb())
    normals = compute_normals(archive, marine)
    assert normals["years"] == [2021, 2022, 2023, 2024, 2025]
    assert normals["sea_years"] == [2023, 2024, 2025]
    july = normals["days"]["07-15"]
    assert july["tmax"] == pytest.approx(31, abs=0.3)
    assert july["sea"] == pytest.approx(27, abs=0.3)
    assert "02-29" in normals["days"]

    s = summarize_trip(date(2027, 7, 10), date(2027, 7, 17), normals)
    assert s["source"] == "climate" and s["trip_days"] == 7
    assert s["air_temp_max"] == pytest.approx(31, abs=0.5)
    assert s["sea_temp"] == pytest.approx(27, abs=0.5)
    assert s["sunshine_hours"] == 10.0
    assert s["summary"].startswith("gorąco, ciepłe morze")
    winter = summarize_trip(date(2027, 1, 10), date(2027, 1, 17), normals)
    assert winter["summary"].startswith("chłodno, zimne morze")


@pytest.mark.asyncio
async def test_trip_weather_caches_normals_and_uses_forecast(db_session):
    fake = FakeWeb()
    async with fake.client() as client:
        loc = await resolve_location(db_session, "Grecja", "Rodos", None, client)
        assert loc.source == "curated" and fold(loc.label) == "rodos grecja"
        far = await trip_weather(db_session, loc, date(2027, 7, 1), date(2027, 7, 8), client=client,
                                 today=date(2026, 12, 10))
        assert far["source"] == "climate" and far["basis"]["air_years"][-1] == 2025
        calls = len(fake.calls)
        soon = date.today() + timedelta(days=2)
        near = await trip_weather(db_session, loc, soon, soon + timedelta(days=20), client=client)
        # normals came from the database; only the two forecast calls went out
        assert fake.calls[calls:] == ["api.open-meteo.com", "marine-api.open-meteo.com"]
        assert near["source"] == "mixed"
        assert near["daily"][0]["tmax"] == 40.0
    await db_session.rollback()


@pytest.mark.asyncio
async def test_resolve_location_geocodes_unknown_place_in_right_country(db_session):
    fake = FakeWeb()
    async with fake.client() as client:
        loc = await resolve_location(db_session, "Grecja", "Wyspa Nieznana", "Lindos Bay", client)
        assert (loc.latitude, loc.longitude, loc.source) == (36.1, 28.0, "geocoding")
        again = await resolve_location(db_session, "Grecja", "Wyspa Nieznana", "Lindos Bay", client)
        assert again.key == destination_key("Grecja", "Wyspa Nieznana", "Lindos Bay")
        assert fake.calls.count("geocoding-api.open-meteo.com") == 1
    await db_session.rollback()


# ---------------------------------------------------------------- API


@pytest.fixture
def fake_web(monkeypatch):
    fake = FakeWeb()
    monkeypatch.setattr(httpx, "AsyncClient", fake.client)
    return fake


async def _make_offers(db_session):
    now = datetime.now(UTC)
    common = dict(
        title="t", departure_city="Katowice", adults=2, children=0, transport_type="flight",
        currency="PLN", is_available=True, first_seen_at=now, last_seen_at=now, meal_type="all_inclusive",
    )
    tag = uuid.uuid4().hex[:8]
    a = Offer(external_id=f"a{tag}", provider="itaka", country="Grecja", region="Kreta",
              hotel_name=f"Sunwing {tag}", hotel_stars=4, hotel_rating=8.6, review_count=300,
              review_source="itaka", review_details={"categories": {"beach": 9.1, "room": 6.5}},
              departure_date=date(2027, 7, 1), return_date=date(2027, 7, 8), duration_nights=7,
              price_total=Decimal("6000"), price_per_person=Decimal("3000"), **common)
    b = Offer(external_id=f"b{tag}", provider="wakacje_pl", country="Egipt", region="Hurghada",
              hotel_name=f"Albatros {tag}", hotel_stars=5, hotel_rating=8.9, review_count=715,
              review_source="wakacje_pl", departure_date=date(2027, 7, 3), return_date=date(2027, 7, 13),
              duration_nights=10, price_total=Decimal("5800"), price_per_person=Decimal("2900"), **common)
    db_session.add_all([a, b])
    await db_session.commit()
    return a, b


@pytest.mark.asyncio
async def test_api_compare_and_single_endpoints(db_session, fake_web):
    a, b = await _make_offers(db_session)
    client = TestClient(app)

    put = client.put("/api/trip-cost/settings", json={
        "airports": {"Katowice": {"transport_round_trip_pln": 100, "parking_per_day_pln": 20}}})
    assert put.status_code == 200
    assert client.get("/api/trip-cost/settings").json()["airports"]["Katowice"]["parking_per_day_pln"] == 20

    cost = client.get(f"/api/offers/{b.id}/trip-cost").json()
    assert {i["key"] for i in cost["items"]} == {"airport_transport", "parking", "tips", "visa"}
    assert cost["fx"]["source"] == "NBP 2026-12-10"

    weather = client.get(f"/api/offers/{a.id}/weather").json()
    assert weather["available"] and weather["location"]["precision"] == "curated"

    reviews = client.get(f"/api/offers/{a.id}/reviews").json()
    assert "Plaża: 9.1/10" in reviews["pros"]

    r = client.get("/api/compare", params=[("ids", str(a.id)), ("ids", str(b.id))])
    assert r.status_code == 200, r.text
    data = r.json()
    assert [e["offer"]["id"] for e in data["offers"]] == [str(a.id), str(b.id)]
    assert data["best"]["lowest_package_price_per_person"] == str(b.id)
    assert data["best"]["most_nights"] == str(b.id)
    assert data["best"]["best_reviews"] == str(b.id)
    assert data["missing_ids"] == []

    assert client.get("/api/compare", params=[("ids", str(a.id))]).status_code == 400
    assert client.get(f"/api/offers/{uuid.uuid4()}/weather").status_code == 404
    assert client.get("/api/weather/locations").status_code == 200
    client.put("/api/trip-cost/settings", json={})  # reset for other tests


@pytest.mark.asyncio
async def test_forecast_still_used_when_climate_archive_fails(db_session):
    class ArchiveDown(FakeWeb):
        def handler(self, request):
            if request.url.host == "archive-api.open-meteo.com":
                return httpx.Response(502)
            return super().handler(request)

    fake = ArchiveDown()
    async with fake.client() as client:
        loc = await resolve_location(db_session, "Turcja", "Kemer", None, client)
        soon = date.today() + timedelta(days=1)
        near = await trip_weather(db_session, loc, soon, soon + timedelta(days=5), client=client)
        assert near["source"] == "forecast" and near["air_temp_max"] == 40.0
        far = date.today() + timedelta(days=200)
        with pytest.raises(Exception, match="502|Weather"):
            await trip_weather(db_session, loc, far, far + timedelta(days=5), client=client)
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cache_writes_do_not_collide_on_unique_keys(db_session):
    from app.enrichment.store import upsert
    from app.models.enrichment import AppSetting, DestinationLocation

    key = f"race-{uuid.uuid4().hex}"
    for value in ({"n": 1}, {"n": 2}):  # second insert of the same key used to fail
        await upsert(db_session, AppSetting, "key", {"key": key, "value": value})
    loc = {"key": key, "label": "x", "latitude": 1.0, "longitude": 2.0, "source": "curated"}
    await upsert(db_session, DestinationLocation, "key", loc, overwrite=False)
    await upsert(db_session, DestinationLocation, "key", {**loc, "latitude": 9.0}, overwrite=False)
    from sqlalchemy import select
    stored = (await db_session.execute(select(AppSetting.value).where(AppSetting.key == key))).scalar_one()
    lat = (await db_session.execute(
        select(DestinationLocation.latitude).where(DestinationLocation.key == key))).scalar_one()
    assert stored == {"n": 2} and lat == 1.0
    await db_session.rollback()


def test_partial_weather_has_no_whole_trip_rain_totals():
    soon = date.today()
    forecast = {(soon + timedelta(days=i)).isoformat(): {"tmax": 30.0, "rain_prob": 1.0, "rain_mm": 5.0}
                for i in range(2)}
    s = summarize_trip(soon, soon + timedelta(days=7), {}, forecast)
    assert s["partial"] and s["covered_days"] == 2 and s["trip_days"] == 7
    assert s["rainy_days"] is None and s["precipitation_mm"] is None
    assert s["source"] == "forecast"
    assert s["summary"].endswith("często pada")  # share from the days we do know


@pytest.mark.asyncio
async def test_reviews_match_hotel_names_with_accents(db_session):
    from app.enrichment.reviews import review_summary

    now = datetime.now(UTC)
    tag = uuid.uuid4().hex[:6]
    common = dict(
        title="t", country="Tunezja", region="Djerba", departure_city="Katowice", adults=2, children=0,
        transport_type="flight", currency="PLN", is_available=True, first_seen_at=now, last_seen_at=now,
        meal_type="all_inclusive", departure_date=date(2027, 6, 1), return_date=date(2027, 6, 8),
        duration_nights=7, price_total=Decimal("5000"), price_per_person=Decimal("2500"),
    )
    rated = Offer(external_id=f"r{tag}", provider="itaka", hotel_name=f"Méditerranée Thalasso {tag}",
                  hotel_rating=8.8, review_count=400, review_source="itaka", **common)
    unrated = Offer(external_id=f"u{tag}", provider="tui", hotel_name=f"Mediterranee Thalasso {tag}",
                    **common)
    db_session.add_all([rated, unrated])
    await db_session.flush()
    s = await review_summary(db_session, unrated)
    assert s["has_data"] and s["sources"][0]["source"] == "itaka"
    await db_session.rollback()
