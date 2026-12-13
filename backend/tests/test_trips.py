"""Trip features: go anywhere, flight+hotel vs package, risks, hotel check, purchases,
weekly report and the trip plan."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.main import app
from app.models.enrichment import AppSetting
from app.models.flight import FlightFare
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.watchlist import OfferWatchlist
from app.services.app_settings_service import PREFERENCES_KEY
from app.services.personal_service import BLACKLIST_KEY, WATCHED_HOTELS_KEY
from app.trips import itinerary as itin
from app.trips.diy import break_even, verdict
from app.trips.places import departure_iata, destination_iata
from app.trips.risk import assess, risk_penalty
from app.trips.store import (
    DIY_SETTINGS_KEY,
    HOTEL_NOTES_KEY,
    ITINERARY_CACHE_KEY,
    PURCHASES_KEY,
    RISK_NOTES_KEY,
    WEEKLY_REPORT_KEY,
    DiySettings,
    RiskNote,
    RiskNotes,
    WeeklyReportSettings,
)
from app.trips.weekly import WARSAW, build_report, format_report, is_due, send_report

KEYS = [
    PREFERENCES_KEY, BLACKLIST_KEY, WATCHED_HOTELS_KEY, PURCHASES_KEY, HOTEL_NOTES_KEY,
    WEEKLY_REPORT_KEY, RISK_NOTES_KEY, ITINERARY_CACHE_KEY, DIY_SETTINGS_KEY,
]

# far enough in the future that no other test's offers fall in the window
BASE = date.today() + timedelta(days=300)


# --- pure logic --------------------------------------------------------------------------------


def test_iata_mapping():
    assert departure_iata("Warszawa - Chopin") == "WAW"
    assert departure_iata("Katowice-Pyrzowice") == "KTW"
    assert departure_iata("Gdzieś") is None
    assert destination_iata("Egipt", "Hurghada", "Makadi Bay") == ["HRG"]
    assert destination_iata("Grecja", "Kos", None) == ["KGS"]
    assert destination_iata("Grecja", "Kreta", "Chania") == ["CHQ"]
    assert destination_iata("Turcja", None, None)[0] == "AYT"
    assert destination_iata("Hiszpania", "Teneryfa", None) == ["TCI", "TFS"]
    assert destination_iata("Atlantyda", None, None) == []


def test_seasonal_risks_and_heat():
    april = assess("Egipt", "Hurghada", date(2027, 4, 2), date(2027, 4, 9), notes=RiskNotes())
    assert [i["code"] for i in april["items"]] == ["khamsin"]
    assert april["msz"]["level"] is None and april["msz"]["url"].startswith("https://www.gov.pl")

    july = assess("Turcja", "Antalya", date(2027, 7, 20), date(2027, 7, 27), notes=RiskNotes(), tolerance="low")
    codes = {i["code"] for i in july["items"]}
    assert {"heat", "jellyfish", "wildfires"} <= codes
    heat = next(i for i in july["items"] if i["code"] == "heat")
    assert heat["severity"] == 3  # 35°C is too much for low tolerance
    tolerant = assess("Turcja", "Antalya", date(2027, 7, 20), date(2027, 7, 27), notes=RiskNotes(), tolerance="high")
    assert "heat" not in {i["code"] for i in tolerant["items"]}  # 35°C is fine for high tolerance
    medium = assess("Turcja", "Antalya", date(2027, 7, 20), date(2027, 7, 27), notes=RiskNotes())
    assert next(i for i in medium["items"] if i["code"] == "heat")["severity"] == 2

    # canaries: calima only for the islands
    assert "calima" in {i["code"] for i in assess("Hiszpania", "Teneryfa", date(2027, 1, 5), date(2027, 1, 12), notes=RiskNotes())["items"]}
    assert "calima" not in {i["code"] for i in assess("Hiszpania", "Costa Brava", date(2027, 1, 5), date(2027, 1, 12), notes=RiskNotes())["items"]}

    notes = RiskNotes(countries=[RiskNote(country="Egipt", level=4, note="Synaj północny", checked_on=date(2027, 3, 1))])
    a = assess("Egipt", "Hurghada", date(2027, 4, 2), date(2027, 4, 9), notes=notes, today=date(2027, 3, 10))
    assert a["msz"]["level"] == 4 and not a["msz"]["stale"]
    assert a["items"][0]["code"] == "msz"
    assert risk_penalty(a) == 30


def test_break_even_and_verdict():
    cfg = DiySettings(transfer_pp=80, luggage_pp=250, meals_pp_day=0)
    be = break_even(package_pp=3000, persons=2, nights=7, flight_pp=1200, cfg=cfg)
    # 6000 - 2400 - 660 = 2940 -> 420 / night
    assert be["hotel_budget_total"] == 2940 and be["hotel_budget_per_night"] == 420
    code, text = verdict(be, "bed_and_breakfast")
    assert code == "diy_possible" and "420 zł" in text
    assert verdict(be, "all_inclusive")[0] == "diy_possible"
    cheap = break_even(package_pp=1500, persons=2, nights=7, flight_pp=1300, cfg=cfg)
    assert verdict(cheap, "all_inclusive")[0] == "package"
    rich = break_even(package_pp=5000, persons=2, nights=7, flight_pp=600, cfg=cfg)
    assert verdict(rich, "bed_and_breakfast")[0] == "diy_likely"


def test_weekly_is_due():
    cfg = WeeklyReportSettings(weekday=6, hour=18)
    sunday_19 = datetime(2027, 1, 3, 19, 0, tzinfo=WARSAW).astimezone(UTC)
    sunday_10 = datetime(2027, 1, 3, 10, 0, tzinfo=WARSAW).astimezone(UTC)
    monday = datetime(2027, 1, 4, 19, 0, tzinfo=WARSAW).astimezone(UTC)
    assert is_due(cfg, sunday_19) and not is_due(cfg, sunday_10) and not is_due(cfg, monday)
    cfg.last_sent_at = sunday_19 - timedelta(hours=1)
    assert not is_due(cfg, sunday_19)
    assert not is_due(WeeklyReportSettings(enabled=False), sunday_19)


def test_rule_itinerary_and_packing():
    o = Offer(
        id=uuid.uuid4(), hotel_name="Coral Beach", country="Egipt", region="Hurghada", city=None,
        departure_date=date(2027, 2, 1), return_date=date(2027, 2, 8), duration_nights=7,
        departure_city="Katowice", adults=2, children=1, meal_type="all_inclusive",
        outbound_time="16:30", return_time="18:00",
    )
    exc = itin.excursions_for(o.country, o.region, o.city)
    assert exc and "Giftun" in exc[0]["name"]
    days = itin.rule_days(o, exc, "zrownowazony")
    assert len(days) == 8 and days[0]["title"] == "Przylot" and days[-1]["title"] == "Powrót"
    assert "wieczorem" in days[0]["plan"][0]  # afternoon flight
    assert any(d["title"].startswith("Rejs") for d in days)
    packing = itin.packing_list(o, 23, [2])
    flat = [i for g in packing for i in g["items"]]
    assert any("USD" in i for i in flat) and any("Maska" in i for i in flat)
    assert any(g["category"] == "Dla dzieci" for g in packing) and any("Pieluchy" in i for i in flat)
    assert any("Bluza" in i for i in flat)
    assert itin._clean("Wycieczka kosztuje 45 USD od osoby") == "Wycieczka kosztuje (cena u rezydenta) od osoby"


# --- database ----------------------------------------------------------------------------------


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.commit()
        yield session, tag
        await session.rollback()
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.execute(delete(Offer).where(Offer.external_id.like(f"{tag}%")))
        await session.execute(delete(FlightFare).where(FlightFare.depart_date >= BASE - timedelta(days=5)))
        await session.commit()


def _offer(tag, *, hotel, country="Egipt", region="Hurghada", price=3000, dep=BASE, nights=7, city="Katowice",
           deal=70, rating=8.6, meal="all_inclusive", available=True):
    now = datetime.now(UTC)
    return Offer(
        external_id=f"{tag}-{uuid.uuid4().hex}", provider="itaka", title=hotel, country=country, region=region,
        hotel_name=hotel, hotel_stars=4, hotel_rating=rating, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city=city, adults=2, children=0,
        meal_type=meal, transport_type="flight", price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url="https://www.itaka.pl/x", is_available=available, first_seen_at=now, last_seen_at=now,
        deal_score=deal, deal_details={"discount_pct": 18.0},
    )


def _fare(origin, dest, dep, nights, price, observed=None):
    observed = observed or datetime.now(UTC)
    return FlightFare(
        origin=origin, destination=dest, depart_date=dep, return_date=dep + timedelta(days=nights), trip_days=nights,
        price=Decimal(price), transfers=0, observed_on=observed.date(), observed_at=observed, source="collect",
        link=f"/search/{origin}{dep:%d%m}{dest}1", variant="any",
    )


async def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_diy_compare_uses_stored_fare(ctx):
    session, tag = ctx
    o = _offer(tag, hotel="Diy Hotel", price=3000)
    session.add_all([o, _fare("KTW", "HRG", BASE, 7, 1200), _fare("KTW", "HRG", BASE + timedelta(days=1), 7, 900)])
    await session.commit()
    async with await _client() as c:
        r = (await c.get(f"/api/trips/diy/{o.id}", params={"live": "false"})).json()
    assert r["status"] == "ok"
    assert r["fare"]["price_pp"] == 1200 and r["fare"]["exact_dates"]  # exact date beats a cheaper ±1 day
    assert r["hotel_budget_total"] == 6000 - 2400 - 660
    assert r["verdict"] in ("diy_possible", "diy_likely")
    assert "booking.com" in r["hotel_links"]["booking"] and "checkin=" in r["hotel_links"]["booking"]

    other = _offer(tag, hotel="Nowhere", country="Atlantyda", region=None)
    session.add(other)
    await session.commit()
    async with await _client() as c:
        r = (await c.get(f"/api/trips/diy/{other.id}", params={"live": "false"})).json()
    assert r["status"] == "no_route"


async def test_go_anywhere_top3_diverse_with_reasons(ctx):
    session, tag = ctx
    session.add_all([
        _offer(tag, hotel="Egipt Best", price=2500, deal=85),
        _offer(tag, hotel="Egipt Second", price=2400, deal=80),
        _offer(tag, hotel="Grecja Nice", country="Grecja", region="Kreta", price=2800, deal=70, dep=BASE + timedelta(days=60)),
        _offer(tag, hotel="Too Expensive", country="Turcja", region="Antalya", price=9000, deal=95),
        _fare("KTW", "BCN", BASE + timedelta(days=3), 7, 500),
    ])
    await session.commit()
    body = {"budget": 7000, "budget_basis": "total", "date_from": BASE.isoformat(),
            "date_to": (BASE + timedelta(days=90)).isoformat(), "nights_min": 6, "nights_max": 8,
            "adults": 2, "children": 0, "airports": ["Katowice"]}
    async with await _client() as c:
        r = (await c.post("/api/trips/anywhere", json=body)).json()
    titles = [o["title"] for o in r["options"]]
    assert len(titles) == 3
    assert titles[0] == "Egipt Best"
    assert "Too Expensive" not in titles + [o["title"] for o in r["more"]]
    countries = [o["country"] for o in r["options"]]
    assert len(set(countries)) == 3  # one per country when possible
    diy = next(o for o in r["options"] if o["kind"] == "flight_hotel")
    assert diy["hotel_budget_per_night"] == round((7000 - 1000 - 660) / 7)
    assert any("Lot w obie strony" in x for x in diy["reasons"])
    best = r["options"][0]
    assert any("Deal Score 85" in x for x in best["reasons"]) and best["diy"]["status"] in ("no_fare", "ok")
    assert "Egipt Second" in [o["title"] for o in r["more"]]

    # a food allowance is deducted from the money left for the hotel
    async with await _client() as c:
        await c.put("/api/trips/diy-settings", json={"transfer_pp": 80, "luggage_pp": 250, "meals_pp_day": 50, "fare_max_age_days": 7})
        r3 = (await c.post("/api/trips/anywhere", json=body)).json()
    diy3 = next(o for o in r3["options"] + r3["more"] if o["kind"] == "flight_hotel")
    assert diy3["hotel_budget_per_night"] == round((7000 - 1000 - 660 - 700) / 7)

    # blacklist removes a country from both packages and flight ideas
    async with await _client() as c:
        await c.post("/api/settings/blacklist/add", json={"kind": "country", "value": "Egipt"})
        r2 = (await c.post("/api/trips/anywhere", json=body)).json()
    assert all(o["country"] != "Egipt" for o in r2["options"] + r2["more"])


async def test_purchase_tracking_alerts_once_per_drop(ctx):
    session, tag = ctx
    o = _offer(tag, hotel="Bought Hotel", price=3000)
    o.product_fp = "boughtproduct"
    twin = _offer(tag, hotel="Bought  hotel", price=2900, city="Warszawa")  # same trip, other airport
    twin.provider = "tui"
    family = _offer(tag, hotel="Bought Hotel", price=1900, city="Gdańsk")  # 2+2 family price per head
    family.children = 2
    coach = _offer(tag, hotel="Bought Hotel", price=1500, city="Kraków")  # no flight: not the same trip
    coach.transport_type = "bus"
    session.add_all([o, twin, family, coach])
    await session.commit()
    async with await _client() as c:
        r = await c.post("/api/trips/purchases", json={"offer_id": str(o.id), "booking_ref": "ABC1"})
        assert r.status_code == 201
        st = r.json()
        assert st["paid_pp"] == 3000 and st["elsewhere"]["provider"] == "tui" and st["saving_total"] == 200

    from app.trips.purchases import run_purchase_checks

    sent: list[str] = []

    async def sender(text):
        sent.append(text)
        return True

    # 100 zł/os. under the paid price (minimum is max(50 zł, 2%))
    assert (await run_purchase_checks(session, sender))["sent"] == 1
    assert "Różnica: <b>200 zł</b>" in sent[0]
    assert (await run_purchase_checks(session, sender))["sent"] == 0  # no repeat at the same price
    o.price_per_person = Decimal(2800)
    await session.commit()
    assert (await run_purchase_checks(session, sender))["sent"] == 1

    # the same row turned into another product (e.g. other room): its price is not a saving
    from app.trips.purchases import purchase_status
    from app.trips.store import load_purchases

    p = (await load_purchases(session)).items[0]
    p_fp = p.product_fp
    o.product_fp = "otherproduct"
    o.price_per_person = Decimal(1000)
    await session.commit()
    st = await purchase_status(session, p)
    assert st["product_changed"] and st["current_pp"] is None and st["best_now_pp"] == 2900
    o.product_fp = p_fp
    o.price_per_person = Decimal(2800)
    await session.commit()
    async with await _client() as c:
        lst = (await c.get("/api/trips/purchases")).json()
        assert lst[0]["best_now_pp"] == 2800 and lst[0]["lowest_seen_pp"] == 2800
        assert (await c.delete(f"/api/trips/purchases/{o.id}")).status_code == 204
        assert (await c.get("/api/trips/purchases")).json() == []


def test_weekly_budget_uses_tighter_limit():
    from app.services.app_settings_service import UserPreferences
    from app.trips.weekly import _max_pp

    assert _max_pp(UserPreferences()) is None
    assert _max_pp(UserPreferences(budget_total_max=6000, adults=2)) == 3000
    assert _max_pp(UserPreferences(budget_pp_max=2500, budget_total_max=6000, adults=2)) == 2500


def test_fit_telegram_cuts_at_line():
    from app.trips.weekly import fit_telegram

    line = '• <b>Hotel</b> <a href="https://x.pl/' + "a" * 80 + '">oferta</a>'
    text = "\n".join([line] * 60)
    short = fit_telegram(text)
    assert len(short) <= 4000 and short.endswith("\n…")
    assert short.count("<a ") == short.count("</a>") and short.count("<b>") == short.count("</b>")


async def test_weekly_report_sections(ctx):
    session, tag = ctx
    now = datetime.now(UTC)
    cheaper = _offer(tag, hotel="Cheaper Now", price=2500)
    gone = _offer(tag, hotel="Gone Hotel", price=2000, available=False)
    gone.unavailable_since = now - timedelta(days=2)
    worth = _offer(tag, hotel="Worth Buying", price=2200, deal=90, dep=date.today() + timedelta(days=30))
    family = _offer(tag, hotel="Family Price", price=1500, deal=95, dep=date.today() + timedelta(days=30))
    family.children = 2  # per-head family price: not bookable by the 2-adult profile
    session.add(family)
    changed = _offer(tag, hotel="Room Downgraded", price=2400)
    changed.product_fp = "newroom"
    session.add_all([cheaper, gone, worth, changed])
    await session.flush()
    session.add_all([
        PriceHistory(offer_id=cheaper.id, price_total=6000, price_per_person=3000, recorded_at=now - timedelta(days=10)),
        PriceHistory(offer_id=cheaper.id, price_total=5000, price_per_person=2500, recorded_at=now - timedelta(days=1)),
        OfferWatchlist(user_chat_id="app", offer_id=cheaper.id),
        OfferWatchlist(user_chat_id="app", offer_id=gone.id),
        PriceHistory(offer_id=changed.id, price_total=6000, price_per_person=3000, recorded_at=now - timedelta(days=10), product_fp="oldroom"),
        PriceHistory(offer_id=changed.id, price_total=4800, price_per_person=2400, recorded_at=now - timedelta(days=1), product_fp="newroom"),
        OfferWatchlist(user_chat_id="app", offer_id=changed.id),
    ])
    await session.commit()
    report = await build_report(session, now)
    text = format_report(report)
    assert "Cheaper Now" in text and "3 000 zł → <b>2 500 zł</b>" in text
    assert "Gone Hotel" in text.split("Zniknęło")[1]
    assert "Room Downgraded" not in text  # a different room is not a price drop
    assert "Family Price" not in text
    assert "Worth Buying" in text.split("Warto kupić")[1]

    sent = []

    async def sender(t):
        sent.append(t)
        return True

    out = await send_report(session, sender, force=True)
    assert out["sent"] and sent
    async with await _client() as c:
        s = (await c.get("/api/trips/weekly/settings")).json()
        assert s["last_sent_at"] and s["weekday"] == 6
        put = (await c.put("/api/trips/weekly/settings", json={"enabled": False, "weekday": 5, "hour": 9, "max_items": 3})).json()
        assert put["enabled"] is False and put["last_sent_at"] == s["last_sent_at"]
        prev = (await c.get("/api/trips/weekly/preview")).json()
        assert "Raport tygodniowy" in prev["text"]


async def test_hotel_check_notes_and_risk_api(ctx):
    session, tag = ctx
    o = _offer(tag, hotel="Note Hotel", dep=date(2027, 4, 3) if date.today() < date(2027, 4, 3) else BASE)
    session.add(o)
    await session.commit()
    async with await _client() as c:
        r = (await c.get("/api/trips/hotel-check", params={"name": "Note Hotel", "country": "Egipt", "region": "Hurghada"})).json()
        keys = {link["key"] for link in r["links"]}
        assert {"reviews_tripadvisor", "photos_holidaycheck", "map_beach"} <= keys and r["note"] is None
        saved = (await c.put("/api/trips/hotel-notes", json={"name": " note  HOTEL", "country": "Egipt", "rating": 4, "note": "Plaża piaszczysta", "checked": {"plaza": True}})).json()
        assert saved["rating"] == 4
        r = (await c.get("/api/trips/hotel-check", params={"name": "Note Hotel", "country": "Egipt"})).json()
        assert r["note"]["note"] == "Plaża piaszczysta"
        # emptying the note removes it
        await c.put("/api/trips/hotel-notes", json={"name": "Note Hotel", "country": "Egipt"})
        assert (await c.get("/api/trips/hotel-notes")).json() == []

        await c.put("/api/trips/risk-notes/Egipt", json={"country": "x", "level": 2, "note": "Unikać granicy z Libią"})
        risk = (await c.get(f"/api/trips/risk/{o.id}")).json()
        assert risk["msz"]["level"] == 2 and risk["msz"]["label"].startswith("Zachowaj szczególną")
        assert (await c.delete("/api/trips/risk-notes/Egipt")).json()["countries"] == []


async def test_itinerary_rules_and_gemini(ctx, monkeypatch):
    session, tag = ctx
    o = _offer(tag, hotel="Plan Hotel")
    session.add(o)
    await session.commit()
    monkeypatch.setattr(itin, "gemini_enabled", lambda: False)
    async with await _client() as c:
        r = (await c.post(f"/api/trips/itinerary/{o.id}", json={"pace": "relaks"})).json()
    assert r["source"] == "rules" and len(r["days"]) == 8 and r["packing"] and not r["gemini_configured"]

    calls = []

    async def fake_generate_json(**kw):
        calls.append(kw)
        return {
            "days": [{"day": i, "title": f"Dzień {i}", "plan": ["Plaża", "Rejs za 30 EUR"]} for i in range(1, 9)],
            "excursions": [{"name": "Giftun", "why": "rafa", "tip": "weź maskę"}],
            "packing_extra": ["Buty do wody"],
            "tips": ["Pij dużo wody"],
        }

    monkeypatch.setattr(itin, "gemini_enabled", lambda: True)
    monkeypatch.setattr(itin, "generate_json", fake_generate_json)
    async with await _client() as c:
        r = (await c.post(f"/api/trips/itinerary/{o.id}", json={"pace": "aktywny"})).json()
        assert r["source"] == "gemini" and r["days"][1]["plan"][1] == "Rejs za (cena u rezydenta)"
        assert r["packing"][-1]["category"] == "Specjalnie na ten wyjazd"
        again = (await c.post(f"/api/trips/itinerary/{o.id}", json={"pace": "aktywny"})).json()
    assert again["cached"] and len(calls) == 1
