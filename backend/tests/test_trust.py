"""Price re-check at the agency, condition changes, plan B and 'why no alert' (test database)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals import verify as verify_mod
from app.deals.alerts import evaluate_deal_alerts
from app.deals.plan_b import find_plan_b, notify_gone_watched
from app.deals.service import rescore_countries
from app.deals.verify import verify_offers
from app.deals.why_no_alert import explain_profile
from app.main import app
from app.models.enums import MealType, Provider, TransportType
from app.models.offer import Offer
from app.models.offer_event import OfferEvent
from app.models.price_history import PriceHistory
from app.models.travel_profile import TravelProfile
from app.models.watchlist import OfferWatchlist
from app.providers.schemas import NormalizedOffer


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = f"Trustland-{uuid.uuid4().hex[:6]}"
    async with async_session_factory() as session:
        yield session, country
        await session.rollback()
        await session.execute(delete(TravelProfile).where(TravelProfile.countries.any(country)))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()


def _offer(country, price, *, hotel, days_ahead=60, nights=7, city="Katowice", seen_ago=timedelta(0), stars=4):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=days_ahead)
    o = Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title=hotel, country=country,
        region="Wyspa", hotel_name=hotel, hotel_stars=stars, hotel_rating=8.5,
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

    async def __call__(self, text, markup=None):
        self.messages.append(text)
        return True


# --- verify_offers ------------------------------------------------------------------


async def test_fresh_import_counts_as_confirmation_without_request(ctx):
    session, country = ctx
    o = _offer(country, 2000, hotel="Swiezy")
    session.add(o)
    await session.flush()
    fetch = _fetcher(None)
    checks = await verify_offers(session, [o], fetch=fetch)
    assert checks[o.id].status == "confirmed" and checks[o.id].source == "import"
    assert fetch.calls == []
    assert o.price_check_status == "confirmed"


async def test_recheck_confirms_same_price(ctx):
    session, country = ctx
    o = _offer(country, 2000, hotel="Pewny", seen_ago=timedelta(hours=2))
    session.add(o)
    await session.flush()
    fetch = _fetcher([_normalized(o)])
    checks = await verify_offers(session, [o], fetch=fetch, force=True)
    c = checks[o.id]
    assert c.status == "confirmed" and c.source == "recheck"
    assert fetch.calls == [("itaka", country)]
    assert datetime.now(UTC) - o.last_seen_at < timedelta(minutes=1)


async def test_recheck_detects_price_and_condition_change(ctx):
    session, country = ctx
    o = _offer(country, 2000, hotel="Zmienny", seen_ago=timedelta(hours=2))
    session.add(o)
    await session.flush()
    n = _normalized(o, price_per_person=Decimal(2150), price_total=Decimal(4300), outbound_time="05:00")
    checks = await verify_offers(session, [o], fetch=_fetcher([n]), force=True)
    c = checks[o.id]
    assert c.status == "changed"
    assert c.old_price == 2000 and c.new_price == 2150
    assert "Drożej o 150 zł/os." == c.note
    assert [x["text"] for x in c.changes] == ["Godzina wylotu: 10:00 → 05:00"]
    assert o.price_per_person == Decimal(2150)
    await session.flush()
    kinds = (await session.execute(select(OfferEvent.kind).where(OfferEvent.offer_id == o.id))).scalars().all()
    assert "product_change" in kinds and "price_verified" in kinds


async def test_recheck_gone_when_hotel_listed_without_this_date(ctx):
    session, country = ctx
    o = _offer(country, 2000, hotel="Wyprzedany", seen_ago=timedelta(hours=2))
    other_date = _offer(country, 2100, hotel="Wyprzedany", days_ahead=67)
    session.add(o)
    await session.flush()
    checks = await verify_offers(session, [o], fetch=_fetcher([_normalized(other_date)]), force=True)
    assert checks[o.id].status == "gone"
    assert o.is_available is False and o.availability_status == "gone_variant"


async def test_recheck_unverifiable_when_agency_silent_or_hotel_absent(ctx):
    session, country = ctx
    a = _offer(country, 2000, hotel="Cisza", seen_ago=timedelta(hours=2))
    session.add(a)
    await session.flush()
    assert (await verify_offers(session, [a], fetch=_fetcher(None), force=True))[a.id].status == "unverifiable"
    other = _offer(country, 2000, hotel="Inny Hotel")
    checks = await verify_offers(session, [a], fetch=_fetcher([_normalized(other)]), force=True)
    assert checks[a.id].status == "unverifiable"
    assert a.is_available is True  # not seen is not the same as gone


# --- the alert gate -----------------------------------------------------------------


async def _market(session, country, deal_seen_ago=timedelta(0)):
    market = [_offer(country, 3400 + i * 20, hotel=f"Hotel {i}") for i in range(20)]
    deal = _offer(country, 2700, hotel="Okazja Resort", seen_ago=deal_seen_ago)
    session.add_all([*market, deal])
    session.add(TravelProfile(name="Wyspa", countries=[country], is_active=True))
    await session.flush()
    await rescore_countries(session, [country])
    return market, deal


async def test_alert_carries_confirmation_line(ctx):
    session, country = ctx
    market, deal = await _market(session, country)
    out = Outbox()
    events = await evaluate_deal_alerts(session, [*market, deal], sender=out, fetch=_fetcher(None))
    assert len(events) == 1
    assert "✅ Cena potwierdzona w ITAKA" in out.messages[0]
    assert events[0].metadata_json["price_check"]["status"] == "confirmed"


async def test_alert_held_when_recheck_shows_higher_price(ctx):
    session, country = ctx
    market, deal = await _market(session, country, deal_seen_ago=timedelta(hours=2))
    dearer = _normalized(deal, price_per_person=Decimal(2900), price_total=Decimal(5800))
    out = Outbox()
    events = await evaluate_deal_alerts(session, [deal], sender=out, fetch=_fetcher([dearer]))
    assert events == [] and out.messages == []
    assert deal.price_check_status == "changed" and deal.price_per_person == Decimal(2900)


async def test_alert_held_when_agency_cannot_be_checked(ctx):
    session, country = ctx
    market, deal = await _market(session, country, deal_seen_ago=timedelta(hours=2))
    out = Outbox()
    assert await evaluate_deal_alerts(session, [deal], sender=out, fetch=_fetcher(None)) == []
    assert deal.price_check_status == "unverifiable"


async def test_alert_mentions_recent_condition_change(ctx):
    session, country = ctx
    market, deal = await _market(session, country)
    session.add(OfferEvent(offer_id=deal.id, kind="product_change",
                           details={"from": {"outbound_time": "10:00"}, "to": {"outbound_time": "05:00"}}))
    await session.flush()
    out = Outbox()
    await evaluate_deal_alerts(session, [*market, deal], sender=out, fetch=_fetcher(None))
    assert "Zmiana warunków: Godzina wylotu: 10:00 → 05:00" in out.messages[0]


# --- plan B -------------------------------------------------------------------------


async def test_plan_b_prefers_same_hotel_then_similar(ctx):
    session, country = ctx
    gone = _offer(country, 2500, hotel="Ulubiony")
    gone.is_available = False
    same_later = _offer(country, 2600, hotel="Ulubiony", days_ahead=63)
    same_far = _offer(country, 2400, hotel="Ulubiony", days_ahead=75)
    similar = _offer(country, 2550, hotel="Sasiad")
    too_dear = _offer(country, 4000, hotel="Drogi")
    worse = _offer(country, 2000, hotel="Gorszy", stars=2)
    session.add_all([gone, same_later, same_far, similar, too_dear, worse])
    await session.flush()
    plan = await find_plan_b(session, gone)
    assert [x["id"] for x in plan["same_hotel"]] == [str(same_later.id), str(same_far.id)]
    assert plan["same_hotel"][0]["why"].startswith("Ten sam hotel, wylot 3 dni później")
    assert "+100 zł/os." in plan["same_hotel"][0]["why"]
    assert [x["hotel_name"] for x in plan["similar"]] == ["Sasiad"]


async def test_plan_b_message_sent_once_per_disappearance(ctx):
    session, country = ctx
    gone = _offer(country, 2500, hotel="Znikajacy")
    alt = _offer(country, 2600, hotel="Znikajacy", days_ahead=62)
    session.add_all([gone, alt])
    await session.flush()
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=gone.id, last_notified_price=gone.price_per_person))
    since = datetime.now(UTC) - timedelta(seconds=1)
    gone.is_available = False
    gone.availability_status = "gone_variant"
    gone.unavailable_since = datetime.now(UTC)
    await session.flush()
    out = Outbox()
    assert await notify_gone_watched(session, since=since, sender=out) == 1
    assert "Obserwowana oferta zniknęła" in out.messages[0] and "Plan B" in out.messages[0]
    assert await notify_gone_watched(session, since=since, sender=out) == 0
    assert len(out.messages) == 1


# --- why no alert -------------------------------------------------------------------


async def test_why_no_alert_names_blocking_filter(ctx):
    session, country = ctx
    session.add_all([_offer(country, 3000 + i * 10, hotel=f"H{i}") for i in range(5)])
    p = TravelProfile(name="Za tanio", countries=[country], budget_max=1000, is_active=True)
    session.add(p)
    await session.flush()
    r = await explain_profile(session, p)
    assert r["steps"][1]["count"] == 0
    assert "budżet" in r["verdict"] and r["blockers"][0] == {"filter": "budżet", "extra_offers": 5}


async def test_why_no_alert_score_below_threshold(ctx):
    session, country = ctx
    market = [_offer(country, 3400 + i * 20, hotel=f"Hotel {i}") for i in range(20)]
    session.add_all(market)
    p = TravelProfile(name="Wyspa", countries=[country], is_active=True, notification_policy="MUST_SEE_ONLY")
    session.add(p)
    await session.flush()
    await rescore_countries(session, [country])
    r = await explain_profile(session, p)
    assert "żadna nie jest dość tania" in r["verdict"]
    assert r["near_misses"] and r["near_misses"][0]["missing_points"] > 0


# --- API ----------------------------------------------------------------------------


async def test_trust_api(ctx, monkeypatch):
    session, country = ctx
    o = _offer(country, 2000, hotel="Api Hotel", seen_ago=timedelta(hours=2))
    alt = _offer(country, 2100, hotel="Api Hotel", days_ahead=64)
    p = TravelProfile(name="Api", countries=[country], is_active=True)
    session.add_all([o, alt, p])
    await session.flush()
    session.add(OfferEvent(offer_id=o.id, kind="product_change",
                           details={"from": {"meal_type": "all_inclusive"}, "to": {"meal_type": "half_board"}}))
    await session.commit()
    monkeypatch.setattr(verify_mod, "fetch_listing", _fetcher([_normalized(alt)]))

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(f"/api/offers/{o.id}/changes")
        assert r.status_code == 200
        assert r.json()[0]["changes"][0]["text"] == "Wyżywienie: All inclusive → Śniadania i obiadokolacje"

        r = await client.get(f"/api/offers/{o.id}/plan-b")
        assert r.json()["same_hotel"][0]["id"] == str(alt.id)

        r = await client.get(f"/api/profiles/{p.id}/why-no-alert")
        assert r.status_code == 200 and r.json()["verdict"]

        r = await client.post(f"/api/offers/{o.id}/verify")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["check"]["status"] == "gone" and body["check"]["label"] == "Oferta zniknęła u biura"
        assert body["offer"]["price_check_status"] == "gone"
        assert body["plan_b"]["same_hotel"][0]["id"] == str(alt.id)


async def test_same_offer_twice_is_checked_once(ctx):
    """One offer can back alerts of two saved searches; the second pass must not see the
    already-updated row and call it 'confirmed'."""
    session, country = ctx
    o = _offer(country, 2000, hotel="Dwa Wyszukiwania", seen_ago=timedelta(hours=2))
    session.add(o)
    await session.flush()
    n = _normalized(o, price_per_person=Decimal(2300), price_total=Decimal(4600))
    checks = await verify_offers(session, [o, o], fetch=_fetcher([n]), force=True)
    assert checks[o.id].status == "changed" and checks[o.id].new_price == 2300


async def test_plan_b_retried_after_failed_delivery(ctx):
    session, country = ctx
    gone = _offer(country, 2500, hotel="Pechowy")
    session.add(gone)
    await session.flush()
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=gone.id, last_notified_price=gone.price_per_person))
    gone.is_available = False
    gone.availability_status = "gone_variant"
    gone.unavailable_since = datetime.now(UTC) - timedelta(hours=5)  # earlier import
    await session.flush()

    async def down(text):
        return False

    assert await notify_gone_watched(session, sender=down) == 0
    out = Outbox()
    assert await notify_gone_watched(session, sender=out) == 1  # next run, no import window
    old = _offer(country, 2500, hotel="Dawno")
    old.is_available = False
    old.availability_status = "gone_variant"
    old.unavailable_since = datetime.now(UTC) - timedelta(days=30)
    session.add(old)
    await session.flush()
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=old.id, last_notified_price=old.price_per_person))
    await session.flush()
    assert await notify_gone_watched(session, sender=out) == 0  # old news is not sent


async def test_manual_check_that_finds_offer_back_resets_plan_b(ctx):
    session, country = ctx
    o = _offer(country, 2000, hotel="Powracajacy", seen_ago=timedelta(hours=2))
    session.add(o)
    await session.flush()
    w = OfferWatchlist(user_chat_id="chat", offer_id=o.id, last_notified_price=o.price_per_person,
                       plan_b_sent_at=datetime.now(UTC) - timedelta(days=1))
    session.add(w)
    o.is_available = False
    o.availability_status = "gone_variant"
    await session.flush()
    checks = await verify_offers(session, [o], fetch=_fetcher([_normalized(o)]), force=True)
    assert checks[o.id].status == "confirmed" and o.is_available
    await session.refresh(w)
    assert w.plan_b_sent_at is None
