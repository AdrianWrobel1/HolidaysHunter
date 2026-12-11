"""run_import on saved real pages: deal scores stored, availability tracked per row."""

from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.models.enums import Provider
from app.models.offer import Offer
from app.providers.itaka.normalizer import ItakaNormalizer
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


def _entry(raw_offers):
    class FakeImporter:
        async def fetch_offers(self, filter_params=None):
            return [dict(r) for r in raw_offers]

    return SimpleNamespace(create_provider=FakeImporter, create_normalizer=ItakaNormalizer)


async def test_import_scores_and_tracks_rows(session, monkeypatch):
    from app.services import import_service

    raw = SOURCES[Provider.ITAKA].parse(_html(Provider.ITAKA))
    assert len(raw) >= 10
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()

    rows = (await session.execute(select(Offer).where(Offer.provider == "itaka"))).scalars().all()
    assert rows and all(o.deal_details is not None for o in rows)
    assert all(o.travel_score == o.deal_score for o in rows)
    for o in rows:
        d = o.deal_details
        assert d["label"] and d["confidence"] in ("high", "medium", "low", "none")
        assert d["score"] is None or 0 <= d["score"] <= 100

    # next import misses one row: only that row becomes unavailable
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw[1:]))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    session.expire_all()
    rows = (await session.execute(select(Offer).where(Offer.provider == "itaka"))).scalars().all()
    gone = [o for o in rows if not o.is_available]
    assert len(gone) == 1
    gone_id = gone[0].id

    # and it comes back when seen again
    monkeypatch.setattr(import_service, "get_provider_entry", lambda p: _entry(raw))
    await import_service.run_import(Provider.ITAKA, session)
    await session.commit()
    session.expire_all()
    back = await session.get(Offer, gone_id)
    assert back.is_available
