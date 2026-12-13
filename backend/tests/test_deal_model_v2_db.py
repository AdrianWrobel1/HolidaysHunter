"""Deal model v2 against the test database: variant linking, availability, back in stock."""

import copy
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.deals.alerts import evaluate_deal_alerts
from app.models.enums import Provider
from app.models.offer import Offer
from app.models.offer_event import OfferEvent
from app.models.price_history import PriceHistory
from app.models.watchlist import OfferWatchlist
from tests.test_deals_import_pipeline import _entry
from tests.test_golden_pages import SOURCES, _html


@pytest.fixture
async def session():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_factory() as s:
        await s.execute(delete(Offer).where(Offer.provider == Provider.ITAKA.value))
        await s.commit()
        yield s
        await s.rollback()
        await s.execute(delete(Offer).where(Offer.provider == Provider.ITAKA.value))
        await s.commit()


async def _rows(session):
    session.expire_all()
    return (await session.execute(select(Offer).where(Offer.provider == "itaka"))).scalars().all()


async def test_reissued_rate_id_keeps_one_variant_and_its_history(session, monkeypatch):
    from app.services import import_service

    raw = SOURCES[Provider.ITAKA].parse(_html(Provider.ITAKA))
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    before = await _rows(session)
    assert all(o.variant_key and o.product_fp for o in before)
    assert all(o.hotel_code for o in before)  # ITAKA search page has no room code

    # same trip, new rate id and a lower price (ITAKA re-publishes rates)
    raw2 = copy.deepcopy(raw)
    target = raw2[0]
    old_id = target.get("id")
    target["id"] = f"{old_id}-reissued"
    price_field = "price" if target.get("price") else None
    if price_field:
        target["price"] = int(target["price"] * 0.9)
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw2))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    after = await _rows(session)
    assert len(after) == len(before)  # no new row for the re-issued id
    moved = next(o for o in after if o.external_id == f"{old_id}-reissued")
    hist = (
        await session.execute(select(PriceHistory).where(PriceHistory.offer_id == moved.id))
    ).scalars().all()
    if price_field:
        assert len(hist) == 2 and all(h.product_fp == moved.product_fp for h in hist)


async def test_gone_status_and_events(session, monkeypatch):
    from app.services import import_service

    raw = SOURCES[Provider.ITAKA].parse(_html(Provider.ITAKA))
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw[1:]))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    gone = [o for o in await _rows(session) if not o.is_available]
    assert len(gone) == 1
    assert gone[0].availability_status in ("gone_variant", "gone_hotel", "departed")
    assert gone[0].unavailable_since is not None
    events = (
        await session.execute(select(OfferEvent).where(OfferEvent.offer_id == gone[0].id))
    ).scalars().all()
    assert [e.kind for e in events] == ["gone"]

    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    back = await session.get(Offer, gone[0].id)
    assert back.is_available and back.availability_status == "available"
    kinds = {
        e.kind
        for e in (
            await session.execute(select(OfferEvent).where(OfferEvent.offer_id == back.id))
        ).scalars().all()
    }
    assert kinds == {"gone", "back_in_stock"}


async def test_back_in_stock_alert_for_watched_offer(session):
    now = datetime.now(UTC)
    dep = now.date() + timedelta(days=40)
    o = Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title="Back Resort", country="Grecja",
        region="Kreta", hotel_name="Back Resort", hotel_stars=4, hotel_rating=8.5,
        departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7,
        departure_city="Katowice", adults=2, children=0, meal_type="all_inclusive",
        transport_type="flight", price_total=Decimal(5000), price_per_person=Decimal(2500),
        offer_url="https://www.itaka.pl/back", is_available=True,
        first_seen_at=now - timedelta(days=5), last_seen_at=now,
    )
    o.price_history = [PriceHistory(price_total=o.price_total, price_per_person=o.price_per_person)]
    session.add(o)
    await session.flush()
    session.add(OfferWatchlist(user_chat_id="chat", offer_id=o.id, last_notified_price=Decimal(2600)))
    await session.flush()

    sent = []

    async def sender(text, markup):
        sent.append(text)
        return True

    events = await evaluate_deal_alerts(session, [o], reappeared=[o], sender=sender)
    assert len(events) == 1 and events[0].alert_type == "reappeared"
    assert "znów dostępna" in sent[0]


async def test_wakacje_operators_are_never_merged_by_variant(session):
    from app.services.import_service import VARIANT_TAKEOVER_PROVIDERS

    assert VARIANT_TAKEOVER_PROVIDERS == {"itaka"}


def test_migrated_history_gets_a_segment_boundary():
    from types import SimpleNamespace as NS

    from app.deals.variant import current_segment
    from app.services.import_service import _update_offer

    d = datetime(2027, 1, 17).date()
    existing = Offer(
        external_id="x", provider="itaka", title="H", country="Hiszpania", region=None, city=None,
        hotel_name="H", hotel_stars=4, hotel_rating=8, departure_date=d, return_date=d + timedelta(days=7),
        duration_nights=7, departure_city="Warszawa", adults=2, children=0, meal_type="all_inclusive",
        transport_type="flight", price_total=Decimal(4000), price_per_person=Decimal(2000),
    )
    old_row = PriceHistory(price_total=Decimal(4000), price_per_person=Decimal(2000))
    existing.price_history = [old_row]
    from app.models.enums import MealType, TransportType
    from app.providers.schemas import NormalizedOffer

    base = dict(
        external_id="x", provider=Provider.ITAKA, title="H", country="Hiszpania", hotel_name="H",
        departure_date=d, return_date=d + timedelta(days=7), duration_nights=7,
        departure_city="Warszawa", adults=2, children=0, transport_type=TransportType.FLIGHT,
        price_total=Decimal(4000), price_per_person=Decimal(2000), hotel_code="HC",
    )
    # unchanged first v2 import: no product change, history stamped
    _, change = _update_offer(existing, NormalizedOffer(meal_type=MealType.ALL_INCLUSIVE, **base))
    assert change is None
    stamped = existing.product_fp
    assert stamped and old_row.product_fp == stamped
    # board downgrade later: fingerprint moves, so old prices fall out of the segment
    _, change = _update_offer(existing, NormalizedOffer(meal_type=MealType.BED_AND_BREAKFAST, **base))
    assert change is not None and existing.product_fp != stamped
    rows = [NS(product_fp=stamped), NS(product_fp=existing.product_fp)]
    assert len(current_segment(rows, existing.product_fp)) == 1
