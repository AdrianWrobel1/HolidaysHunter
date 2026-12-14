"""Data retention job (app/maintenance/retention.py)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.main import app
from app.maintenance.retention import LEGACY_DATA_CUTOFF, run_retention, storage_report
from app.models.offer import Offer
from app.models.offer_archive import OfferPriceArchive
from app.models.price_history import PriceHistory
from app.models.watchlist import AlertTimeline, OfferWatchlist
from app.trips.store import Purchase, Purchases, save_purchases

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
TODAY = NOW.date()


@pytest.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    tag = f"ret-{uuid.uuid4().hex[:8]}"
    async with async_session_factory() as session:
        yield session, tag
        await session.rollback()
        await session.execute(delete(Offer).where(Offer.title.like(f"{tag}%")))
        await session.execute(delete(OfferPriceArchive).where(OfferPriceArchive.country.like(f"{tag}%")))
        await save_purchases(session, Purchases())
        await session.commit()


def _offer(tag, *, provider="itaka", ext=None, price=3000, dep=None, available=True, gone_days=None, country=None):
    dep = dep or TODAY + timedelta(days=60)
    return Offer(
        external_id=ext or f"{tag}-{uuid.uuid4().hex}", provider=provider, title=f"{tag} hotel",
        country=country or tag, region="Hurghada", hotel_name=f"{tag} hotel", hotel_stars=4, hotel_rating=8.5,
        departure_date=dep, return_date=dep + timedelta(days=7), duration_nights=7, departure_city="Katowice",
        adults=2, children=0, meal_type="all_inclusive", transport_type="flight",
        price_total=Decimal(price) * 2, price_per_person=Decimal(price), offer_url="https://x.pl/o",
        is_available=available, availability_status="available" if available else "gone_hotel",
        unavailable_since=NOW - timedelta(days=gone_days) if gone_days is not None else None,
        first_seen_at=NOW - timedelta(days=90), last_seen_at=NOW,
        deal_score=70, deal_details={"big": "x" * 50}, price_check_details={"status": "ok"},
    )


def _ph(offer, price, at):
    return PriceHistory(offer_id=offer.id, price_per_person=Decimal(price), price_total=Decimal(price) * 2, recorded_at=at)


async def _get(session, offer):
    return (await session.execute(select(Offer).where(Offer.id == offer.id).execution_options(populate_existing=True))).scalar_one_or_none()


async def test_marks_past_departures(ctx):
    session, tag = ctx
    past, future = _offer(tag, dep=TODAY - timedelta(days=3)), _offer(tag)
    session.add_all([past, future])
    await session.commit()
    await run_retention(session, now=NOW)
    assert (await _get(session, past)).availability_status == "departed"
    assert not (await _get(session, past)).is_available
    assert (await _get(session, future)).is_available


async def test_legacy_rainbow_and_wakacje_rows_go_unless_watched(ctx):
    session, tag = ctx
    old_r = _offer(tag, provider="rainbow", ext=f"12345-{tag}")
    old_w = _offer(tag, provider="wakacje_pl", ext=f"999-{tag}")
    new_r = _offer(tag, provider="rainbow", ext=f"rpl:{tag}:2027-01-01:7n:KTW:ai")
    watched = _offer(tag, provider="rainbow", ext=f"777-{tag}")
    session.add_all([old_r, old_w, new_r, watched])
    await session.flush()
    session.add(OfferWatchlist(user_chat_id="app", offer_id=watched.id))
    await session.commit()
    report = await run_retention(session, now=NOW)
    assert report.counts["legacy_ids"] >= 2
    assert await _get(session, old_r) is None and await _get(session, old_w) is None
    assert await _get(session, new_r) is not None and await _get(session, watched) is not None


async def test_legacy_price_glitches_and_duplicate_history(ctx):
    session, tag = ctx
    o = _offer(tag, provider="rainbow", ext=f"rpl:{tag}:x", price=3000)
    itaka = _offer(tag, price=3000)
    session.add_all([o, itaka])
    await session.flush()
    before = LEGACY_DATA_CUTOFF - timedelta(days=30)
    glitch = _ph(o, 6000, before)  # old "total as per person" bug
    fine_old = _ph(o, 3300, before + timedelta(days=1))
    real_drop = _ph(itaka, 6000, before)  # another agency halving its price: a real move, stays
    grosze = _ph(itaka, 300000, before + timedelta(days=1))  # grosze read as złote
    session.add_all([real_drop, grosze])
    after = _ph(o, 3100, LEGACY_DATA_CUTOFF + timedelta(days=1))
    dupe = _ph(o, 3100, LEGACY_DATA_CUTOFF + timedelta(days=2))
    last = _ph(o, 3000, LEGACY_DATA_CUTOFF + timedelta(days=3))
    session.add_all([glitch, fine_old, after, dupe, last])
    await session.commit()
    await run_retention(session, now=NOW)
    left = (
        await session.execute(select(PriceHistory.id).where(PriceHistory.offer_id == o.id))
    ).scalars().all()
    assert set(left) == {fine_old.id, after.id, last.id}
    left_itaka = (
        await session.execute(select(PriceHistory.id).where(PriceHistory.offer_id == itaka.id))
    ).scalars().all()
    assert left_itaka == [real_drop.id]


async def test_slims_long_gone_offers_but_not_protected_or_recent(ctx):
    session, tag = ctx
    old_gone = _offer(tag, available=False, gone_days=40)
    recent = _offer(tag, available=False, gone_days=5)
    bought = _offer(tag, available=False, gone_days=40)
    session.add_all([old_gone, recent, bought])
    await session.flush()
    await save_purchases(session, Purchases(items=[Purchase(offer_id=str(bought.id), paid_pp=2900)]))
    session.add(_ph(old_gone, 3000, NOW - timedelta(days=60)))
    await session.commit()
    await run_retention(session, now=NOW)
    g = await _get(session, old_gone)
    assert g.deal_details is None and g.price_check_details is None
    assert g.price_per_person == 3000  # core facts and history stay
    assert (await session.execute(select(PriceHistory).where(PriceHistory.offer_id == g.id))).scalars().first()
    assert (await _get(session, recent)).deal_details is not None
    assert (await _get(session, bought)).deal_details is not None


async def test_archives_offers_older_than_two_years(ctx):
    session, tag = ctx
    dep = TODAY - timedelta(days=800)
    a = _offer(tag, dep=dep, price=2000, available=False, gone_days=800)
    b = _offer(tag, dep=dep, price=3000, available=False, gone_days=800)
    keep = _offer(tag, dep=TODAY - timedelta(days=400), available=False, gone_days=400)  # last year: stays
    session.add_all([a, b, keep])
    await session.flush()
    session.add(_ph(a, 1800, NOW - timedelta(days=900)))
    await session.commit()
    report = await run_retention(session, now=NOW)
    assert report.counts["archived"] >= 2
    assert await _get(session, a) is None and await _get(session, b) is None
    assert await _get(session, keep) is not None
    row = (await session.execute(select(OfferPriceArchive).where(OfferPriceArchive.country == tag))).scalar_one()
    assert row.offers == 2 and row.price_min == 2000 and row.price_max == 3000 and row.price_median == 2500
    assert row.lowest_seen_median == 2400  # a was 1800 at its lowest
    assert row.departure_month == dep.replace(day=1)


async def test_trims_old_alert_log(ctx):
    session, tag = ctx
    o = _offer(tag)
    session.add(o)
    await session.flush()
    old = AlertTimeline(timestamp=NOW - timedelta(days=200), offer_id=o.id, priority_score=50, priority_level="x",
                        price_per_person=3000, notification_status="sent")
    new = AlertTimeline(timestamp=NOW - timedelta(days=2), offer_id=o.id, priority_score=50, priority_level="x",
                        price_per_person=3000, notification_status="sent")
    session.add_all([old, new])
    await session.commit()
    await run_retention(session, now=NOW)
    left = (await session.execute(select(AlertTimeline.id).where(AlertTimeline.offer_id == o.id))).scalars().all()
    assert left == [new.id]


async def test_dry_run_changes_nothing(ctx):
    session, tag = ctx
    legacy = _offer(tag, provider="rainbow", ext=f"1-{tag}")
    past = _offer(tag, dep=TODAY - timedelta(days=1))
    session.add_all([legacy, past])
    await session.commit()
    report = await run_retention(session, dry_run=True, now=NOW)
    assert report.counts["legacy_ids"] >= 1 and report.counts["departed"] >= 1
    assert await _get(session, legacy) is not None
    assert (await _get(session, past)).is_available


async def test_storage_api(ctx):
    session, tag = ctx
    session.add(_offer(tag, provider="wakacje_pl", ext=f"5-{tag}"))
    await session.commit()
    rep = await storage_report(session)
    assert rep["database_bytes"] > 0 and rep["legacy_offers"] >= 1 and rep["tables"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/api/settings/storage")
        assert r.status_code == 200 and "offers_by_status" in r.json()
        r = await c.post("/api/settings/storage/cleanup", params={"dry_run": "true"})
        assert r.status_code == 200 and r.json()["dry_run"] is True


def test_qa_caches_are_bounded(monkeypatch):
    from app.services import qa_service as qa

    monkeypatch.setattr(qa, "RAW_PAYLOAD_CACHE_MAX", 3)
    qa._RAW_PAYLOAD_CACHE.clear()
    for i in range(10):
        qa.store_raw_payload("itaka", str(i), {"i": i})
    assert list(qa._RAW_PAYLOAD_CACHE) == [("itaka", "7"), ("itaka", "8"), ("itaka", "9")]
    assert qa.get_raw_payload("itaka", "9") == {"i": 9} and qa.get_raw_payload("itaka", "1") is None
    qa.clear_import_audit_records()
    for i in range(qa.IMPORT_AUDIT_MAX + 10):
        qa.store_import_audit_record({"i": i})
    assert len(qa.get_import_audit_records()) == qa.IMPORT_AUDIT_MAX
    qa.clear_import_audit_records()
    qa._RAW_PAYLOAD_CACHE.clear()
