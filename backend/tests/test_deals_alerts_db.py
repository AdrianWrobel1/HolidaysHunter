"""Deal scores + Telegram alerts + deals API against the test database."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.core.config import settings
from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.alerts import evaluate_deal_alerts
from app.deals.service import rescore_countries
from app.main import app
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.travel_profile import TravelProfile
from app.models.watchlist import OfferIgnore, OfferWatchlist


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    country = f"Testland-{uuid.uuid4().hex[:6]}"
    async with async_session_factory() as session:
        yield session, country
        await session.rollback()
        await session.execute(delete(TravelProfile).where(TravelProfile.countries.any(country)))
        await session.execute(delete(Offer).where(Offer.country == country))
        await session.commit()


def _offer(country, price, *, hotel, days_ahead=60, nights=7, provider="itaka", city="Katowice"):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=days_ahead)
    o = Offer(
        external_id=uuid.uuid4().hex, provider=provider, title=hotel, country=country,
        region="Wyspa", hotel_name=hotel, hotel_stars=4, hotel_rating=8.5,
        departure_date=dep, return_date=dep + timedelta(days=nights), duration_nights=nights,
        departure_city=city, adults=2, children=0, meal_type="all_inclusive",
        transport_type="flight", price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url=f"https://www.itaka.pl/{hotel.replace(' ', '-')}", is_available=True,
        first_seen_at=now - timedelta(days=10), last_seen_at=now,
    )
    o.price_history = [PriceHistory(price_total=o.price_total, price_per_person=o.price_per_person)]
    return o


async def _seed(session, country):
    market = [_offer(country, 3400 + i * 20, hotel=f"Hotel {i}") for i in range(20)]
    deal = _offer(country, 2700, hotel="Okazja Resort")
    deal_other_airport = _offer(country, 2750, hotel="Okazja Resort", city="Warszawa")
    session.add_all([*market, deal, deal_other_airport])
    await session.flush()
    return market, deal, deal_other_airport


class Outbox:
    def __init__(self):
        self.messages = []

    async def __call__(self, text, markup):
        self.messages.append(text)
        return True


async def test_saved_search_alert_once_then_only_on_further_drop(ctx):
    session, country = ctx
    market, deal, twin = await _seed(session, country)
    session.add(TravelProfile(name="Test wyspa", countries=[country], budget_max=4000, is_active=True))
    await session.flush()
    await rescore_countries(session, [country])
    assert deal.deal_score >= 62 and deal.deal_details["label"] in ("Dobra cena", "Super okazja")
    assert market[10].deal_score is not None

    out = Outbox()
    events = await evaluate_deal_alerts(session, [*market, deal, twin], sender=out)
    # one message for the resort (cheapest airport), none for typical-price hotels
    assert len(events) == 1 and len(out.messages) == 1
    msg = out.messages[0]
    assert "Okazja Resort" in msg and "Katowice" in msg and "2 700 zł/os." in msg
    assert "Taniej o" in msg and "https://www.itaka.pl/Okazja-Resort" in msg

    # next import, same prices: silence
    out2 = Outbox()
    assert await evaluate_deal_alerts(session, [*market, deal, twin], sender=out2) == []
    assert out2.messages == []

    # the other airport alone is the same hotel/date: still silence
    assert await evaluate_deal_alerts(session, [twin], sender=Outbox()) == []

    # real further drop: one more message
    deal.price_per_person = Decimal(2500)
    deal.price_total = Decimal(5000)
    out3 = Outbox()
    await evaluate_deal_alerts(session, [deal], sender=out3)
    assert len(out3.messages) == 1 and "Potaniała o 7%" in out3.messages[0]


async def test_invalid_offer_never_alerts(ctx):
    session, country = ctx
    market, deal, twin = await _seed(session, country)
    session.add(TravelProfile(name="Test", countries=[country], is_active=True))
    for o in (deal, twin):
        o.offer_url = None  # broken deep link
    await session.flush()
    await rescore_countries(session, [country])
    out = Outbox()
    await evaluate_deal_alerts(session, [deal, twin], sender=out)
    assert out.messages == []


async def test_watched_offer_price_drop(ctx):
    session, country = ctx
    market, deal, twin = await _seed(session, country)
    watched = market[5]
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=watched.id,
                               last_notified_price=watched.price_per_person))
    await session.flush()
    await rescore_countries(session, [country])

    out = Outbox()
    watched.price_per_person -= Decimal(10)  # too small to bother
    await evaluate_deal_alerts(session, [watched], sender=out)
    assert out.messages == []

    old = watched.price_per_person
    watched.price_per_person = old - Decimal(300)
    watched.price_total = watched.price_per_person * 2
    await evaluate_deal_alerts(session, [watched], sender=out)
    assert len(out.messages) == 1
    assert "Obserwowana oferta potaniała" in out.messages[0]


async def test_deals_api(ctx, monkeypatch):
    session, country = ctx
    market, deal, twin = await _seed(session, country)
    soon = _offer(country, 3000, hotel="Szybki Wylot", days_ahead=5)
    session.add(soon)
    await session.commit()
    monkeypatch.setattr(settings, "telegram_chat_id", "")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/deals/rescore")
        assert r.status_code == 200, r.text

        r = await client.get("/api/deals/top", params={"country": country})
        assert r.status_code == 200
        top = r.json()
        assert top[0]["offer"]["hotel_name"] == "Okazja Resort"
        assert len([t for t in top if t["offer"]["hotel_name"] == "Okazja Resort"]) == 1

        r = await client.get("/api/deals/last-minute", params={"country": country, "days": 14})
        assert [x["offer"]["hotel_name"] for x in r.json()] == ["Szybki Wylot"]
        assert r.json()[0]["reasons"][0] == "Wylot za 5 dni."

        r = await client.get(f"/api/deals/offer/{deal.id}")
        body = r.json()
        assert body["score"] >= 62 and body["valid_for_alerts"] is True

        r = await client.get("/api/deals/best-time", params={"country": country})
        assert r.json()["recommendation"]["verdict"] == "insufficient_data"

        assert (await client.post(f"/api/watchlist/{deal.id}")).status_code == 201
        items = (await client.get("/api/watchlist")).json()
        assert [i["offer"]["id"] for i in items] == [str(deal.id)]
        assert (await client.delete(f"/api/watchlist/{deal.id}")).status_code == 204
        assert (await client.get("/api/watchlist")).json() == []


async def test_undelivered_alert_is_retried_next_import(ctx):
    session, country = ctx
    market, deal, twin = await _seed(session, country)
    session.add(TravelProfile(name="Retry", countries=[country], is_active=True))
    await session.flush()
    await rescore_countries(session, [country])

    async def telegram_down(text, markup):
        return False

    assert await evaluate_deal_alerts(session, [deal, twin], sender=telegram_down) == []
    out = Outbox()
    events = await evaluate_deal_alerts(session, [deal, twin], sender=out)
    assert len(events) == 1 and "Okazja Resort" in out.messages[0]


async def test_variant_compared_with_cheapest_announced_price(ctx):
    session, country = ctx
    market, deal, twin = await _seed(session, country)  # deal 2700 (KTW), twin 2750 (WAW)
    session.add(TravelProfile(name="Warianty", countries=[country], is_active=True))
    await session.flush()
    await rescore_countries(session, [country])
    out = Outbox()
    await evaluate_deal_alerts(session, [deal], sender=out)  # announced at 2700
    twin.price_per_person, twin.price_total = Decimal(2500), Decimal(5000)
    await evaluate_deal_alerts(session, [twin], sender=out)  # announced at 2500
    assert len(out.messages) == 2
    deal.price_per_person, deal.price_total = Decimal(2600), Decimal(5200)
    await evaluate_deal_alerts(session, [deal], sender=out)  # dearer than 2500: silence
    assert len(out.messages) == 2


async def test_ignored_watched_offer_stays_silent(ctx):
    session, country = ctx
    market, _deal, _twin = await _seed(session, country)
    watched = market[5]
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=watched.id,
                               last_notified_price=watched.price_per_person))
    session.add(OfferIgnore(user_chat_id="chat", offer_id=watched.id))
    await session.flush()
    await rescore_countries(session, [country])
    watched.price_per_person -= Decimal(400)
    watched.price_total = watched.price_per_person * 2
    out = Outbox()
    await evaluate_deal_alerts(session, [watched], sender=out)
    assert out.messages == []


async def test_implausible_prices_do_not_set_the_market(ctx):
    session, country = ctx
    target = _offer(country, 3000, hotel="Zwykly Hotel")
    broken = [_offer(country, 100000, hotel=f"Zepsuty {i}") for i in range(6)]
    session.add_all([target, *broken])
    await session.flush()
    await rescore_countries(session, [country])
    assert target.deal_score is None  # no sane comparables, no fake 97% bargain
    assert target.deal_details["comparables"] == 0


async def test_self_transport_variant_does_not_hide_flight_deal(ctx):
    session, country = ctx
    _market, deal, twin = await _seed(session, country)
    drive = _offer(country, 1000, hotel="Okazja Resort")
    drive_market = [_offer(country, 990 + i * 5, hotel=f"Auto {i}") for i in range(6)]
    for o in (drive, *drive_market):
        o.transport_type = "self_transport"
    session.add_all([drive, *drive_market])
    session.add(TravelProfile(name="Oba", countries=[country], is_active=True))
    await session.flush()
    await rescore_countries(session, [country])
    out = Outbox()
    await evaluate_deal_alerts(session, [deal, twin, drive], sender=out)
    assert drive.deal_score is not None and drive.deal_score < 62
    assert any("2 700 zł/os." in m for m in out.messages)
