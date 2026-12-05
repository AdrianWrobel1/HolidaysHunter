import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.core.config import settings
from app.database.session import async_session_factory
from app.models.enums import Provider
from app.models.travel_profile import TravelProfile
from app.providers.registry import get_all_providers
from app.services.import_service import run_import

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


DEFAULT_COUNTRIES = ["Hiszpania"]


async def _countries_to_scan() -> list[str]:
    """Countries from all active travel profiles; falls back to DEFAULT_COUNTRIES."""
    try:
        async with async_session_factory() as session:
            rows = await session.execute(
                select(TravelProfile.countries).where(TravelProfile.is_active.is_(True))
            )
            countries: list[str] = []
            for (profile_countries,) in rows:
                for c in profile_countries or []:
                    if c and c not in countries:
                        countries.append(c)
            return countries or list(DEFAULT_COUNTRIES)
    except Exception:
        logger.exception("Scheduler: could not read profile countries, using defaults")
        return list(DEFAULT_COUNTRIES)


async def _run_provider_import(provider: Provider) -> None:
    """Job function executed by the scheduler for each provider.

    Imports every country used by an active travel profile (not only Spain).
    Each country gets its own database session so one failure cannot block others.
    """
    countries = await _countries_to_scan()
    logger.info("Scheduler: starting import for %s, countries=%s", provider.value, countries)
    for country in countries:
        try:
            async with async_session_factory() as session:
                await run_import(provider, session, filter_params={"country": [country]})
                await session.commit()
        except Exception:
            logger.exception("Scheduler: import failed for %s / %s", provider.value, country)


def configure_scheduler() -> None:
    """Register import jobs for all registered providers.

    Each provider gets its own independent job so they can run on
    different schedules and failures are isolated.
    """
    providers = get_all_providers()

    now = datetime.now(timezone.utc)
    for i, provider in enumerate(providers):
        # First run shortly after startup (staggered so browsers don't all start at once),
        # then every import_interval_minutes.
        scheduler.add_job(
            _run_provider_import,
            trigger="interval",
            minutes=settings.import_interval_minutes,
            args=[provider],
            id=f"import_{provider.value}",
            name=f"Import {provider.value}",
            replace_existing=True,
            next_run_time=now + timedelta(seconds=30 + i * 90),
            max_instances=1,
            coalesce=True,
        )
        logger.info(
            "Scheduler: registered %s import every %d minutes",
            provider.value,
            settings.import_interval_minutes,
        )


def start_scheduler() -> None:
    configure_scheduler()
    scheduler.start()
    logger.info("Scheduler started")


def stop_scheduler() -> None:
    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")
