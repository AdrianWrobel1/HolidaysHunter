"""Periodic import of offers from every provider.

Each run imports, for every provider, each configured country
(IMPORT_COUNTRIES, plus countries of active travel profiles) one country at a
time. Imports are serialized process-wide: they launch headless browsers and
the app runs on small hosting plans.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.core.config import settings
from app.core.countries import normalize_country_name
from app.database.session import async_session_factory
from app.models.enums import Provider
from app.models.travel_profile import TravelProfile
from app.providers.registry import get_all_providers
from app.services.import_service import run_import

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

# One import at a time across scheduled jobs and manual /skanuj.
_import_lock = asyncio.Lock()


def _dedupe_countries(names: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        if not name:
            continue
        canonical = normalize_country_name(name) or name
        if canonical in seen:
            continue
        seen.add(canonical)
        result.append(canonical)
    return result


async def _profile_countries() -> list[str]:
    try:
        async with async_session_factory() as session:
            rows = await session.execute(
                select(TravelProfile.countries).where(TravelProfile.is_active.is_(True))
            )
            return [c for (countries,) in rows for c in (countries or [])]
    except Exception:
        logger.exception("Scheduler: could not read travel profile countries")
        return []


async def get_import_countries() -> list[str]:
    """Configured countries followed by any extra countries from active profiles."""
    countries = list(settings.import_country_list)
    if settings.import_profile_countries:
        countries += await _profile_countries()
    return _dedupe_countries(countries)


def build_filter_params(country: str) -> dict:
    params: dict = {"country": [country]}
    departure_cities = settings.import_departure_city_list
    if departure_cities:
        params["departure_city"] = departure_cities
    return params


async def import_provider_country(provider: Provider, country: str) -> bool:
    """Import one provider for one country in its own session. Never raises."""
    async with _import_lock:
        try:
            async with async_session_factory() as session:
                await run_import(provider, session, filter_params=build_filter_params(country))
                await session.commit()
            return True
        except Exception:
            logger.exception("Scheduler: import failed for %s / %s", provider.value, country)
            return False


async def run_provider_import(provider: Provider) -> None:
    """Scheduled job: import every configured country for one provider."""
    countries = await get_import_countries()
    logger.info("Scheduler: import %s, countries=%s", provider.value, countries)
    ok = 0
    for country in countries:
        ok += await import_provider_country(provider, country)
    logger.info("Scheduler: import %s done, %d/%d countries ok", provider.value, ok, len(countries))


async def run_full_import() -> dict[str, int]:
    """Import all providers x all countries (used by Telegram /skanuj).

    Returns number of successful country imports per provider.
    """
    countries = await get_import_countries()
    results: dict[str, int] = {}
    for provider in get_all_providers():
        results[provider.value] = 0
        for country in countries:
            results[provider.value] += await import_provider_country(provider, country)
    return results


async def rescore_all_offers() -> None:
    """Recompute deal scores for every available offer (once after startup)."""
    from app.deals.service import rescore_countries
    from app.models.offer import Offer

    try:
        async with async_session_factory() as session:
            countries = (
                await session.execute(
                    select(Offer.country).where(Offer.is_available.is_(True)).distinct()
                )
            ).scalars().all()
            await rescore_countries(session, countries)
            await session.commit()
    except Exception:
        logger.exception("Scheduler: startup rescore failed")


def configure_scheduler() -> None:
    """Register one interval job per provider, staggered after startup."""
    now = datetime.now(UTC)
    scheduler.add_job(
        rescore_all_offers,
        trigger="date",
        run_date=now + timedelta(seconds=20),
        id="rescore_all",
        replace_existing=True,
    )
    for i, provider in enumerate(get_all_providers()):
        scheduler.add_job(
            run_provider_import,
            trigger="interval",
            minutes=settings.import_interval_minutes,
            args=[provider],
            id=f"import_{provider.value}",
            name=f"Import {provider.value}",
            replace_existing=True,
            # First run shortly after startup, staggered so browsers don't all start at once.
            next_run_time=now + timedelta(seconds=60 + i * 120),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )
        logger.info(
            "Scheduler: registered %s import every %d minutes",
            provider.value,
            settings.import_interval_minutes,
        )


def start_scheduler() -> None:
    if not settings.scheduler_enabled:
        logger.info("Scheduler disabled (SCHEDULER_ENABLED=false)")
        return
    configure_scheduler()
    scheduler.start()
    logger.info(
        "Scheduler started: countries=%s, departure_cities=%s",
        settings.import_country_list,
        settings.import_departure_city_list or "all",
    )


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
