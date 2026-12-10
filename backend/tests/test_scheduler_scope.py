"""Scheduler country coverage and import availability scope."""

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.database.base import Base
from app.models.enums import Provider
from app.models.offer import Offer
from app.scheduler import scheduler as sched
from app.services.import_service import _mark_unavailable


def _offer(country: str) -> Offer:
    return Offer(
        external_id=f"scope-test-{uuid.uuid4()}",
        provider=Provider.ITAKA.value,
        title="Test",
        country=country,
        hotel_name="Hotel Test",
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


@pytest.fixture
async def session():
    # Own engine without pooling: the shared engine's connections belong to
    # other tests' event loops.
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        yield s
        await s.rollback()
    await engine.dispose()


async def _scenario(session, filter_params, seen_countries):
    spain_seen, spain_gone, greece = _offer("Hiszpania"), _offer("Hiszpania"), _offer("Grecja")
    session.add_all([spain_seen, spain_gone, greece])
    await session.flush()
    await _mark_unavailable(
        session,
        Provider.ITAKA,
        {spain_seen.external_id},
        filter_params=filter_params,
        seen_countries=seen_countries,
    )
    return spain_seen, spain_gone, greece


async def test_unfiltered_import_only_touches_seen_countries(session):
    spain_seen, spain_gone, greece = await _scenario(session, None, {"Hiszpania"})
    assert spain_seen.is_available
    assert not spain_gone.is_available
    assert greece.is_available  # previously: marked unavailable


async def test_country_filter_scopes_to_that_country(session):
    _, spain_gone, greece = await _scenario(session, {"country": ["Hiszpania"]}, {"Hiszpania"})
    assert not spain_gone.is_available
    assert greece.is_available


async def test_requested_but_not_fetched_country_is_untouched(session):
    # Providers fetch only the first requested country today.
    _, _, greece = await _scenario(
        session, {"country": ["Hiszpania", "Grecja"]}, {"Hiszpania"}
    )
    assert greece.is_available


def test_default_countries_and_departure_cities(monkeypatch):
    assert settings.import_country_list[:2] == ["Hiszpania", "Grecja"]
    assert len(settings.import_country_list) == 9
    monkeypatch.setattr(settings, "import_departure_cities", "Warszawa, Katowice")
    assert sched.build_filter_params("Grecja") == {
        "country": ["Grecja"],
        "departure_city": ["Warszawa", "Katowice"],
    }
    monkeypatch.setattr(settings, "import_departure_cities", "")
    assert sched.build_filter_params("Grecja") == {"country": ["Grecja"]}


async def test_import_countries_merge_profiles_without_duplicates(monkeypatch):
    monkeypatch.setattr(settings, "import_countries", "Hiszpania, Grecja")
    monkeypatch.setattr(settings, "import_profile_countries", True)
    profile_countries = AsyncMock(return_value=["grecja", "Portugalia"])
    monkeypatch.setattr(sched, "_profile_countries", profile_countries)
    assert await sched.get_import_countries() == ["Hiszpania", "Grecja", "Portugalia"]


async def test_provider_job_imports_every_country(monkeypatch):
    countries = AsyncMock(return_value=["Hiszpania", "Turcja"])
    monkeypatch.setattr(sched, "get_import_countries", countries)
    run_import = AsyncMock()
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.TUI)
    requested = [call.kwargs["filter_params"]["country"] for call in run_import.await_args_list]
    assert requested == [["Hiszpania"], ["Turcja"]]


async def test_one_failing_country_does_not_stop_others(monkeypatch):
    countries = AsyncMock(return_value=["Hiszpania", "Turcja"])
    monkeypatch.setattr(sched, "get_import_countries", countries)
    run_import = AsyncMock(side_effect=[RuntimeError("boom"), None])
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.TUI)
    assert run_import.await_count == 2


def test_scheduler_disabled(monkeypatch):
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    sched.start_scheduler()
    assert not sched.scheduler.running
