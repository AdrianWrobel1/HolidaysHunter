"""Pytest fixtures for HolidaysHunter test suite."""

import asyncio
import os

# Tests run each async test in its own event loop (pytest-asyncio default). A pooled
# asyncpg connection is bound to the loop that opened it, so reusing it from another
# loop fails with "another operation is in progress" / "attached to a different loop".
# NullPool opens a fresh connection per session. Must be set before `app` is imported.
os.environ.setdefault("HH_DB_NULLPOOL", "1")

# Existing API tests call endpoints without logging in; auth is tested
# explicitly in tests/test_auth.py. Must run before app.core.config is imported.
os.environ.setdefault("AUTH_DISABLED", "true")
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("TELEGRAM_MODE", "off")

# Never run the suite against the real database: the session start below drops all tables.
# Tests use "<configured database>_test" (created on demand) unless TEST_DATABASE_URL is set.
# Importing app.core.config creates the `settings` singleton from the real configuration, so
# the singleton itself is re-pointed before app.database.session builds the engine from it.
from app.core.config import settings  # noqa: E402

_configured_url = settings.database_url
_test_url = os.environ.get("TEST_DATABASE_URL") or (
    _configured_url
    if _configured_url.split("?", 1)[0].rsplit("/", 1)[-1].endswith("_test")
    else _configured_url.split("?", 1)[0] + "_test"
)
os.environ["DATABASE_URL"] = _test_url
settings.database_url = _test_url

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

import app.models  # noqa: E402,F401  Ensure all models are registered in Base.metadata
from app.database.base import Base  # noqa: E402
from app.database.session import async_session_factory, engine  # noqa: E402


def pytest_addoption(parser):
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="Run tests that hit real travel-agency websites (need network access).",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "live: test talks to real travel-agency websites; skipped without --run-live"
    )


def pytest_sessionstart(session):
    """Start every run from an empty schema so leftovers from a previous run can't leak in."""

    async def _ensure_database() -> None:
        import asyncpg
        from sqlalchemy.engine import make_url

        url = make_url(_test_url)
        conn = await asyncpg.connect(
            user=url.username, password=url.password, host=url.host, port=url.port or 5432,
            database="postgres",
        )
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database)
            if not exists:
                await conn.execute(f'CREATE DATABASE "{url.database}"')
        finally:
            await conn.close()

    if not str(engine.url.database or "").endswith("_test"):
        raise pytest.UsageError(
            f"Refusing to run tests: engine points at {engine.url.database!r}, not a *_test database"
        )

    async def _reset() -> None:
        try:
            await _ensure_database()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.run_sync(Base.metadata.create_all)
        except OSError:
            pass  # no database available: DB-backed tests will report it themselves

    asyncio.run(_reset())


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-live") or os.environ.get("HH_RUN_LIVE") == "1":
        return
    skip_live = pytest.mark.skip(reason="live test: run with --run-live (needs network access)")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest_asyncio.fixture
async def db_session():
    """Yield an async database session connected to configured DB."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session_factory() as session:
        yield session
        await session.commit()
