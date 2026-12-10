"""Pytest fixtures for HolidaysHunter test suite."""

import os

# Existing API tests call endpoints without logging in; auth is tested
# explicitly in tests/test_auth.py. Must run before app.core.config is imported.
os.environ.setdefault("AUTH_DISABLED", "true")
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("TELEGRAM_MODE", "off")

import pytest_asyncio
from app.database.base import Base
from app.database.session import async_session_factory, engine
import app.models  # Ensure all models are registered in Base.metadata


@pytest_asyncio.fixture
async def db_session():
    """Yield an async database session connected to configured DB."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session_factory() as session:
        yield session
        await session.commit()
