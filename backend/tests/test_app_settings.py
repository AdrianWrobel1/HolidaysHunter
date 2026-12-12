"""Settings editable in the app: import scope, alert thresholds, status, new offer filters."""

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.database.base import Base
from app.main import app
from app.models.enrichment import AppSetting
from app.models.enums import Provider
from app.models.offer import Offer
from app.scheduler import scheduler as sched
from app.services.app_settings_service import (
    ALERT_KEY,
    IMPORT_KEY,
    AlertSettings,
    ImportSettings,
    policy_min_score,
)
from app.services.offer_service import list_offers


@pytest.fixture
async def session():
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        await s.execute(delete(AppSetting).where(AppSetting.key.in_([IMPORT_KEY, ALERT_KEY])))
        await s.commit()
        yield s
        await s.rollback()
        await s.execute(delete(AppSetting).where(AppSetting.key.in_([IMPORT_KEY, ALERT_KEY])))
        await s.commit()
    await engine.dispose()


@pytest.fixture
def client():
    return TestClient(app)


def test_import_settings_defaults_follow_env(monkeypatch):
    monkeypatch.setattr(settings, "import_countries", "Grecja, Turcja")
    monkeypatch.setattr(settings, "import_departure_cities", "Katowice")
    monkeypatch.setattr(settings, "import_interval_minutes", 90)
    cfg = ImportSettings()
    assert cfg.countries == ["Grecja", "Turcja"]
    assert cfg.departure_cities == ["Katowice"]
    assert cfg.interval_minutes == 90
    assert cfg.paused is False


def test_import_settings_clean_lists_and_bounds():
    cfg = ImportSettings(countries=[" Grecja", "Grecja", "", "Egipt"], departure_cities=[])
    assert cfg.countries == ["Grecja", "Egipt"]
    with pytest.raises(ValueError):
        ImportSettings(interval_minutes=5)


def test_policy_min_score_uses_settings():
    cfg = AlertSettings(good_deal_score=55, great_deal_score=85)
    assert policy_min_score(None, cfg) == 55
    assert policy_min_score("HIGH_AND_MUST_SEE", cfg) == 55
    assert policy_min_score("MUST_SEE_ONLY", cfg) == 85
    assert policy_min_score("ALL_ALERTS", cfg) == 0
    assert policy_min_score("DAILY_DIGEST", cfg) is None


async def test_saved_import_settings_drive_scheduler(session, monkeypatch):
    from app.services.app_settings_service import save_import_settings

    await save_import_settings(
        session,
        ImportSettings(countries=["Egipt"], departure_cities=["Katowice"], include_profile_countries=False),
    )
    await session.commit()
    run_import = AsyncMock()
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.TUI)
    params = [c.kwargs["filter_params"] for c in run_import.await_args_list]
    assert params == [{"country": ["Egipt"], "departure_city": ["Katowice"]}]


async def test_paused_import_skips_job(session, monkeypatch):
    from app.services.app_settings_service import save_import_settings

    await save_import_settings(session, ImportSettings(countries=["Egipt"], paused=True))
    await session.commit()
    run_import = AsyncMock()
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.TUI)
    run_import.assert_not_awaited()


def test_settings_api_roundtrip(session, client):
    r = client.get("/api/settings/import")
    assert r.status_code == 200
    body = r.json() | {"countries": ["Grecja", "Egipt"], "interval_minutes": 120}
    r = client.put("/api/settings/import", json=body)
    assert r.status_code == 200, r.text
    assert client.get("/api/settings/import").json()["countries"] == ["Grecja", "Egipt"]
    assert client.put("/api/settings/import", json=body | {"interval_minutes": 1}).status_code == 422

    alerts = client.get("/api/settings/alerts").json()
    assert alerts["watch_min_drop_pct"] == 2.0
    r = client.put("/api/settings/alerts", json=alerts | {"good_deal_score": 70})
    assert r.status_code == 200
    assert client.get("/api/settings/alerts").json()["good_deal_score"] == 70

    opts = client.get("/api/settings/import/options").json()
    assert "Grecja" in opts["countries"] and "Katowice" in opts["departure_cities"]

    status = client.get("/api/settings/status").json()
    assert {"offers_total", "offers_available", "providers", "countries", "scheduler"} <= status.keys()


def _offer(**kw) -> Offer:
    base = dict(
        external_id=f"settings-test-{uuid.uuid4()}",
        provider=Provider.ITAKA.value,
        title="Test",
        country="Kraj Testowy",
        hotel_name="Hotel",
        departure_date=date(2027, 6, 1),
        return_date=date(2027, 6, 8),
        duration_nights=7,
        departure_city="Warszawa",
        adults=2,
        children=0,
        meal_type="all_inclusive",
        transport_type="flight",
        price_total=Decimal("6000"),
        price_per_person=Decimal("3000"),
        is_available=True,
    )
    return Offer(**(base | kw))


async def test_rating_and_deal_score_filters(session):
    good = _offer(hotel_rating=Decimal("9.1"), deal_score=85)
    meh = _offer(hotel_rating=Decimal("7.0"), deal_score=50)
    unscored = _offer(hotel_rating=None, deal_score=None)
    session.add_all([good, meh, unscored])
    await session.flush()
    rows, total = await list_offers(session, country=["Kraj Testowy"], hotel_rating_min=8.5)
    assert [o.id for o in rows] == [good.id] and total == 1
    rows, _ = await list_offers(session, country=["Kraj Testowy"], deal_score_min=62)
    assert [o.id for o in rows] == [good.id]
    rows, _ = await list_offers(
        session, country=["Kraj Testowy"], sort_by="deal_score", sort_order="desc"
    )
    assert [o.id for o in rows] == [good.id, meh.id, unscored.id]
