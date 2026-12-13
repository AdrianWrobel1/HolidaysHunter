"""Price-error alerts, the "before you go" checklist and the "Dziś" screen (test database)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals import price_errors
from app.deals.alerts import evaluate_deal_alerts
from app.deals.service import rescore_countries
from app.main import app
from app.models.alert_event import AlertEvent
from app.models.enrichment import AppSetting
from app.models.enums import MealType, Provider, TransportType
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.watchlist import OfferWatchlist
from app.providers.schemas import NormalizedOffer
from app.services.app_settings_service import ALERT_KEY, AlertSettings, save_alert_settings
from app.services.today_service import touch_visit
from app.trips.checklist import checklist, country_rule, required_valid_until
from app.trips.store import (
    PURCHASES_KEY,
    TODAY_VISITS_KEY,
    TRAVEL_DOCUMENTS_KEY,
    Purchase,
    TravelDocument,
    TravelDocuments,
)

KEYS = [ALERT_KEY, PURCHASES_KEY, TRAVEL_DOCUMENTS_KEY, TODAY_VISITS_KEY]


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = f"Errland-{uuid.uuid4().hex[:6]}"
    async with async_session_factory() as session:
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.commit()
        yield session, country
        await session.rollback()
        ids = [o.id for o in (await session.execute(Offer.__table__.select().where(Offer.country == country))).all()]
        if ids:
            await session.execute(delete(AlertEvent).where(AlertEvent.offer_id.in_(ids)))
            await session.execute(delete(OfferWatchlist).where(OfferWatchlist.offer_id.in_(ids)))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await session.commit()


def _offer(country, price, *, hotel, days_ahead=60, nights=7, city="Katowice", seen_ago=timedelta(0)):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=days_ahead)
    o = Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title=hotel, country=country,
        region="Wyspa", hotel_name=hotel, hotel_stars=4, hotel_rating=8.5,
        departure_date=dep, return_date=dep + timedelta(days=nights), duration_nights=nights,
        departure_city=city, adults=2, children=0, meal_type="all_inclusive",
        transport_type="flight", price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url=f"https://www.itaka.pl/{hotel.replace(' ', '-')}", is_available=True,
        outbound_time="10:00", return_time="18:00",
        first_seen_at=now - timedelta(days=10), last_seen_at=now - seen_ago,
    )
    o.price_history = [PriceHistory(price_total=o.price_total, price_per_person=o.price_per_person)]
    return o


def _normalized(o: Offer, **changes) -> NormalizedOffer:
    data = dict(
        external_id=o.external_id, provider=Provider(o.provider), title=o.title, country=o.country,
        region=o.region, hotel_name=o.hotel_name, hotel_stars=float(o.hotel_stars),
        hotel_rating=float(o.hotel_rating), departure_date=o.departure_date, return_date=o.return_date,
        duration_nights=o.duration_nights, departure_city=o.departure_city, adults=o.adults,
        children=o.children, meal_type=MealType(o.meal_type), transport_type=TransportType(o.transport_type),
        price_total=o.price_total, price_per_person=o.price_per_person, offer_url=o.offer_url,
        outbound_time=o.outbound_time, return_time=o.return_time,
    )
    data.update(changes)
    return NormalizedOffer(**data)


def _fetcher(listing):
    calls = []

    async def fetch(provider, country):
        calls.append((provider, country))
        return listing

    fetch.calls = calls
    return fetch


class Outbox:
    def __init__(self):
        self.messages = []

    async def __call__(self, text, markup=None, chat_id=None):
        self.messages.append(text)
        return True


async def _market_with_error(session, country, error_price=1300):
    market = [_offer(country, 3400 + i * 20, hotel=f"Hotel {i}") for i in range(20)]
    err = _offer(country, error_price, hotel="Pomyłka Palace")
    session.add_all([*market, err])
    await session.flush()
    await rescore_countries(session, [country])
    return market, err


# --- detection ---------------------------------------------------------------------------------


def test_detect_needs_outlier_discount_and_comparables():
    class O:
        duration_nights = 7
        price_per_person = 1400
        region = "Kreta"
        country = "Grecja"

    o = O()
    o.deal_details = {
        "discount_pct": 60.0, "comparables": 20, "market_ppn": 500.0, "market_scope": "region",
        "market": {"modified_z": -6.0}, "flags": ["outlier_low"],
    }
    sig = price_errors.detect(o, 40)
    assert sig.level == "error" and sig.label == "Możliwy błąd cenowy"
    assert sig.market_pp == 3500 and sig.saving_pp == 2100 and sig.where == "Kreta"
    o.deal_details = {**o.deal_details, "discount_pct": 45.0}
    assert price_errors.detect(o, 40).level == "ultra"
    assert price_errors.detect(o, 50) is None  # below the user's threshold
    o.deal_details = {**o.deal_details, "comparables": 5}
    assert price_errors.detect(o, 40) is None  # too few to measure "cheap"
    o.deal_details = {**o.deal_details, "comparables": 20, "market": {"modified_z": -2.0}, "flags": []}
    assert price_errors.detect(o, 40) is None  # cheap end of a wide market, not an error


# --- alerts --------------------------------------------------------------------------------------


async def test_price_error_alert_rechecks_agency_and_is_sent_once(ctx):
    session, country = ctx
    market, err = await _market_with_error(session, country)
    assert "outlier_low" in err.deal_details["flags"]
    out = Outbox()
    fetch = _fetcher([_normalized(err)])
    events = await evaluate_deal_alerts(session, [*market, err], sender=out, fetch=fetch)
    assert fetch.calls == [("itaka", country)]  # forced re-read even though the import just saw it
    errs = [e for e in events if e.alert_type == "price_error"]
    assert len(errs) == 1 and errs[0].offer_id == err.id
    text = next(m for m in out.messages if "Pomyłka Palace" in m)
    assert "Możliwy błąd cenowy" in text and "Cena sprawdzona w biurze przed chwilą" in text
    await session.flush()

    # the next import does not repeat it at the same price...
    out2 = Outbox()
    events = await evaluate_deal_alerts(session, [err], sender=out2, fetch=_fetcher([_normalized(err)]))
    assert not [e for e in events if e.alert_type == "price_error"]
    # ...but does after a further drop
    err.price_per_person, err.price_total = Decimal(1200), Decimal(2400)
    await rescore_countries(session, [country])
    cheaper = _normalized(err)
    events = await evaluate_deal_alerts(session, [err], sender=out2, fetch=_fetcher([cheaper]))
    assert [e.alert_type for e in events if e.alert_type == "price_error"] == ["price_error"]


async def test_price_error_held_when_agency_shows_normal_price(ctx):
    session, country = ctx
    market, err = await _market_with_error(session, country)
    out = Outbox()
    real = _normalized(err, price_per_person=Decimal(3300), price_total=Decimal(6600))
    events = await evaluate_deal_alerts(session, [err], sender=out, fetch=_fetcher([real]))
    assert not [e for e in events if e.alert_type == "price_error"]
    assert not any("błąd cenowy" in m for m in out.messages)
    assert err.price_check_status == "changed"


async def test_price_error_alerts_can_be_switched_off(ctx):
    session, country = ctx
    await save_alert_settings(session, AlertSettings(price_error_alerts=False))
    market, err = await _market_with_error(session, country)
    out = Outbox()
    events = await evaluate_deal_alerts(session, [*market, err], sender=out, fetch=_fetcher([_normalized(err)]))
    assert not [e for e in events if e.alert_type == "price_error"]


async def test_parsing_error_is_not_a_price_error(ctx):
    session, country = ctx
    # 35 zł/os./noc is below MIN_PPN: our parser's mistake, not the agency's
    market, err = await _market_with_error(session, country, error_price=245)
    out = Outbox()
    events = await evaluate_deal_alerts(session, [*market, err], sender=out, fetch=_fetcher([_normalized(err)]))
    assert not [e for e in events if e.alert_type == "price_error"]


# --- checklist -------------------------------------------------------------------------------------


def _purchase(country="Egipt", dep=date(2027, 6, 10), nights=7, children=0, bought=None):
    return Purchase(
        offer_id=str(uuid.uuid4()), paid_pp=3000, persons=2 + children, hotel_name="Hotel Test",
        country=country, departure_date=dep, return_date=dep + timedelta(days=nights),
        duration_nights=nights, departure_city="Katowice", adults=2, children=children,
        transport_type="flight", bought_at=bought or datetime(2027, 1, 10, tzinfo=UTC),
    )


def test_passport_rules_by_country():
    eg = _purchase("Egipt")
    assert not country_rule("Egipt").id_card_ok
    assert required_valid_until(eg) == date(2027, 12, 17)  # 6 months after return
    tr = _purchase("Turcja")
    assert country_rule("Turcja").id_card_ok
    assert required_valid_until(tr) == date(2027, 6, 10) + timedelta(days=150)  # from entry
    assert country_rule("Grecja").id_card_ok and country_rule("Atlantyda").passport_months == 6


def test_checklist_flags_expiring_passport_and_ekuz():
    p = _purchase("Egipt")
    docs = TravelDocuments(documents=[
        TravelDocument(person="Adrian", kind="passport", expires_on=date(2027, 9, 1)),
        TravelDocument(person="Ola", kind="passport", expires_on=date(2030, 1, 1)),
        TravelDocument(person="Ola", kind="id_card", expires_on=date(2031, 1, 1)),
    ])
    cl = checklist(p, docs, today=date(2027, 5, 1))
    items = {x["id"]: x for x in cl["items"]}
    assert items["documents"]["warning"] and "Adrian" in items["documents"]["detail"]
    assert "Ola" not in items["documents"]["detail"].split("Problem:")[1]
    assert "visa" in items and items["ekuz"]["auto"]  # EKUZ does not work in Egypt
    assert "roaming" in items
    assert cl["days_left"] == 40 and cl["countdown"] == "Jeszcze 40 dni"
    assert items["final_payment"]["due_date"] == "2027-05-11" and items["final_payment"]["status"] == "later"

    gr = checklist(_purchase("Grecja", children=1), TravelDocuments(documents=[
        TravelDocument(person="Adrian", kind="id_card", expires_on=date(2029, 1, 1)),
    ]), today=date(2027, 6, 5))
    gi = {x["id"]: x for x in gr["items"]}
    assert gi["documents"]["done"] and not gi["documents"]["warning"]  # ID card is enough in the EU
    assert not gi["ekuz"]["auto"] and "visa" not in gi and "roaming" not in gi
    assert "kids_health" in gi
    assert gi["insurance"]["status"] == "overdue" and gi["checkin"]["status"] == "soon"


def test_last_minute_purchase_moves_due_dates_to_purchase_day():
    p = _purchase("Grecja", dep=date(2027, 6, 10), bought=datetime(2027, 6, 3, tzinfo=UTC))
    cl = checklist(p, TravelDocuments(), today=date(2027, 6, 3))
    ekuz = next(x for x in cl["items"] if x["id"] == "ekuz")
    assert ekuz["due_date"] == "2027-06-03" and ekuz["status"] == "soon"


# --- API: checklist ticks, documents, Dziś ---------------------------------------------------------


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_checklist_api_and_today_screen(ctx):
    session, country = ctx
    market, err = await _market_with_error(session, country)
    watched = market[0]
    session.add(OfferWatchlist(user_chat_id="app", offer_id=watched.id))
    old = datetime.now(UTC) - timedelta(days=4)  # before the first-visit window (3 days)
    session.add(PriceHistory(offer_id=watched.id, price_total=Decimal(7400), price_per_person=Decimal(3700), recorded_at=old))
    await session.commit()

    async with _client() as c:
        r = await c.post("/api/trips/purchases", json={"offer_id": str(market[1].id), "paid_pp": 3500})
        assert r.status_code == 201
        r = await c.put("/api/trips/documents", json={"documents": [{"person": "Adrian", "kind": "id_card", "expires_on": "2035-01-01"}]})
        assert r.status_code == 200
        r = await c.get("/api/trips/checklists")
        mine = next(x for x in r.json() if x["offer_id"] == str(market[1].id))
        assert mine["countdown"].startswith("Jeszcze") and mine["total"] > 5
        r = await c.put(f"/api/trips/purchases/{market[1].id}/checklist/insurance", json={"done": True})
        assert next(x for x in r.json()["items"] if x["id"] == "insurance")["done"]
        assert (await c.put(f"/api/trips/purchases/{market[1].id}/checklist/nope", json={"done": True})).status_code == 404
        # editing the purchase keeps the ticks
        await c.post("/api/trips/purchases", json={"offer_id": str(market[1].id), "paid_pp": 3400})
        r = await c.get(f"/api/trips/purchases/{market[1].id}/checklist")
        assert next(x for x in r.json()["items"] if x["id"] == "insurance")["done"]

        r = await c.get("/api/today")
        assert r.status_code == 200
        t = r.json()
        drop = next(x for x in t["watched_drops"] if x["offer"]["id"] == str(watched.id))
        assert drop["before_pp"] == 3700 and drop["now_pp"] == 3400
        assert any(x["offer"]["id"] == str(err.id) for x in t["price_errors"])
        assert any(x["offer_id"] == str(market[1].id) for x in t["trips"])
        assert "items" not in t["trips"][0]


async def test_visit_window(ctx):
    session, _ = ctx
    t0 = datetime(2027, 3, 1, 8, 0, tzinfo=UTC)
    assert await touch_visit(session, t0) == t0 - timedelta(days=3)  # first visit: 3 days back
    # same sitting: the same changes stay visible
    assert await touch_visit(session, t0 + timedelta(minutes=10)) == t0 - timedelta(days=3)
    # a new sitting starts from the end of the previous one
    assert await touch_visit(session, t0 + timedelta(hours=5)) == t0 + timedelta(minutes=10)
