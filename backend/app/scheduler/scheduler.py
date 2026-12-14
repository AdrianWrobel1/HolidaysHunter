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
from app.core.party import FAMILY_PRICING_PROVIDERS, Party
from app.core.countries import normalize_country_name
from app.database.session import async_session_factory
from app.models.enums import Provider
from app.models.travel_profile import TravelProfile
from app.providers.registry import get_all_providers
from app.services.app_settings_service import (
    ImportSettings,
    load_import_settings,
)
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


async def get_import_settings() -> ImportSettings:
    """Import scope saved in Ustawienia, or the env defaults when nothing is saved."""
    try:
        async with async_session_factory() as session:
            return await load_import_settings(session)
    except Exception:
        logger.exception("Scheduler: could not read import settings, using env defaults")
        return ImportSettings()


async def get_import_countries(cfg: ImportSettings | None = None) -> list[str]:
    """Configured countries followed by any extra countries from active profiles."""
    cfg = cfg or await get_import_settings()
    countries = list(cfg.countries)
    if cfg.include_profile_countries:
        countries += await _profile_countries()
    return _dedupe_countries(countries)


def build_filter_params(
    country: str, departure_cities: list[str] | None = None, party: Party | None = None
) -> dict:
    params: dict = {"country": [country]}
    if departure_cities is None:
        departure_cities = settings.import_departure_city_list
    if departure_cities:
        params["departure_city"] = departure_cities
    if party is not None:
        params["party"] = party.as_dict()
    return params


async def get_family_parties() -> list[Party]:
    """Every search profile's party that differs from the default 2 adults, once each
    (two profiles with the same family share one import)."""
    from app.services.search_profiles_service import distinct_parties, profile_parties

    try:
        async with async_session_factory() as session:
            return distinct_parties(await profile_parties(session))
    except Exception:
        logger.exception("Scheduler: could not read the parties of the search profiles")
        return []


async def _import_once(
    provider: Provider, country: str, departure_cities: list[str] | None, party: Party | None
) -> bool:
    async with _import_lock:
        try:
            async with async_session_factory() as session:
                await run_import(
                    provider,
                    session,
                    filter_params=build_filter_params(country, departure_cities, party),
                )
                await session.commit()
            return True
        except Exception:
            logger.exception(
                "Scheduler: import failed for %s / %s%s",
                provider.value, country, f" ({party.label()})" if party else "",
            )
            return False


async def import_provider_country(
    provider: Provider, country: str, departure_cities: list[str] | None = None
) -> bool:
    """Import one provider for one country in its own session. Never raises.

    For every search profile with a family (children or other than 2 adults), when the
    provider takes children's birth dates, another import fetches that family's own prices."""
    ok = await _import_once(provider, country, departure_cities, None)
    if provider.value in FAMILY_PRICING_PROVIDERS:
        for party in await get_family_parties():
            await _import_once(provider, country, departure_cities, party)
    return ok


async def run_provider_import(provider: Provider) -> None:
    """Scheduled job: import every configured country for one provider."""
    cfg = await get_import_settings()
    if cfg.paused:
        logger.info("Scheduler: import %s skipped, paused in settings", provider.value)
        return
    countries = await get_import_countries(cfg)
    logger.info("Scheduler: import %s, countries=%s", provider.value, countries)
    ok = 0
    for country in countries:
        ok += await import_provider_country(provider, country, cfg.departure_cities)
    logger.info("Scheduler: import %s done, %d/%d countries ok", provider.value, ok, len(countries))


async def run_hot_refresh() -> int:
    """Re-import provider x country pairs whose important offers are overdue for their
    lead time (app.deals.refresh). Close departures and watched offers stay fresh without
    raising the global import frequency."""
    from app.deals.refresh import due_refreshes

    cfg = await get_import_settings()
    if cfg.paused:
        return 0
    async with async_session_factory() as session:
        pairs = await due_refreshes(session)
    done = 0
    for provider_value, country in pairs:
        try:
            provider = Provider(provider_value)
        except ValueError:
            continue
        logger.info("Scheduler: hot refresh %s / %s", provider_value, country)
        done += await import_provider_country(provider, country, cfg.departure_cities)
    return done


async def run_full_import() -> dict[str, int]:
    """Import all providers x all countries (used by Telegram /skanuj).

    Returns number of successful country imports per provider.
    """
    cfg = await get_import_settings()
    countries = await get_import_countries(cfg)
    results: dict[str, int] = {}
    for provider in get_all_providers():
        results[provider.value] = 0
        for country in countries:
            results[provider.value] += await import_provider_country(
                provider, country, cfg.departure_cities
            )
    return results


def import_running() -> bool:
    return _import_lock.locked()


def reschedule_imports(interval_minutes: int) -> None:
    """Apply a new import interval to the running scheduler (no-op when it isn't running)."""
    if not scheduler.running:
        return
    for provider in get_all_providers():
        job = scheduler.get_job(f"import_{provider.value}")
        if job is not None:
            job.reschedule(trigger="interval", minutes=interval_minutes)
    logger.info("Scheduler: import interval changed to %d minutes", interval_minutes)


def next_import_runs() -> dict[str, str | None]:
    if not scheduler.running:
        return {}
    out: dict[str, str | None] = {}
    for provider in get_all_providers():
        job = scheduler.get_job(f"import_{provider.value}")
        out[provider.value] = job.next_run_time.isoformat() if job and job.next_run_time else None
    return out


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


async def _apply_saved_interval() -> None:
    cfg = await get_import_settings()
    if cfg.interval_minutes != settings.import_interval_minutes:
        reschedule_imports(cfg.interval_minutes)


async def run_flight_collection() -> None:
    """Scheduled job: cheapest fares from home airports + flight alerts. Never raises."""
    from app.flights.service import collect

    try:
        await collect(async_session_factory)
    except Exception:
        logger.exception("Scheduler: flight collection failed")


async def run_link_watch_check() -> None:
    """Re-check pasted links ("Wklej link"): imported rows every run, agency pages every 6 h."""
    from app.linkwatch.service import check_all

    try:
        async with async_session_factory() as session:
            stats = await check_all(session)
            await session.commit()
        logger.info("Scheduler: link watches %s", stats)
    except Exception:
        logger.exception("Scheduler: link watch check failed")


async def run_trip_watch() -> None:
    """Hourly: price checks for bought trips, and the weekly report when it is due."""
    from app.trips.weekly import hourly_job

    try:
        await hourly_job(async_session_factory)
    except Exception:
        logger.exception("Scheduler: trip watch failed")


async def run_hotel_places() -> None:
    """Every 20 min: hotel facilities, beach distance and airport transfer (OpenStreetMap)."""
    from app.hotels.places import run_hotel_places as job

    try:
        stats = await job(async_session_factory, limit=settings.hotel_places_batch)
        logger.info("Scheduler: hotel places %s", stats)
    except Exception:
        logger.exception("Scheduler: hotel places failed")


async def run_hotel_rating_snapshot() -> None:
    """Daily: store hotel guest ratings that changed (Hotele tab: "rating is dropping")."""
    from app.hotels.ranking import snapshot_ratings

    try:
        async with async_session_factory() as session:
            stats = await snapshot_ratings(session)
        logger.info("Scheduler: hotel rating snapshot %s", stats)
    except Exception:
        logger.exception("Scheduler: hotel rating snapshot failed")


async def run_data_retention() -> None:
    """Daily: tidy the database (app/maintenance/retention.py). Waits for a running import."""
    from app.maintenance.retention import run_retention, vacuum_after

    try:
        for _ in range(30):  # up to 30 min, imports write the same rows
            if not import_running():
                break
            await asyncio.sleep(60)
        async with async_session_factory() as session:
            report = await run_retention(session)
        await vacuum_after(report)
    except Exception:
        logger.exception("Scheduler: data retention failed")


def configure_scheduler() -> None:
    """Register one interval job per provider, staggered after startup."""
    now = datetime.now(UTC)
    scheduler.add_job(
        _apply_saved_interval,
        trigger="date",
        run_date=now + timedelta(seconds=5),
        id="apply_saved_interval",
        replace_existing=True,
    )
    scheduler.add_job(
        rescore_all_offers,
        trigger="date",
        run_date=now + timedelta(seconds=20),
        id="rescore_all",
        replace_existing=True,
    )
    scheduler.add_job(
        run_hot_refresh,
        trigger="interval",
        minutes=30,
        id="hot_refresh",
        name="Hot refresh (lead-time policy)",
        replace_existing=True,
        next_run_time=now + timedelta(minutes=15),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_link_watch_check,
        trigger="interval",
        hours=1,
        id="link_watch_check",
        name="Pasted links check",
        replace_existing=True,
        next_run_time=now + timedelta(minutes=10),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_trip_watch,
        trigger="interval",
        minutes=60,
        id="trip_watch",
        name="Purchases + weekly report",
        replace_existing=True,
        next_run_time=now + timedelta(minutes=5),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_hotel_rating_snapshot,
        trigger="interval",
        hours=24,
        id="hotel_rating_snapshot",
        name="Hotel rating history",
        replace_existing=True,
        next_run_time=now + timedelta(minutes=8),
        max_instances=1,
        coalesce=True,
    )
    if settings.retention_enabled:
        scheduler.add_job(
            run_data_retention,
            trigger="interval",
            hours=24,
            id="data_retention",
            name="Data retention (clean-up)",
            replace_existing=True,
            next_run_time=now + timedelta(minutes=45),
            max_instances=1,
            coalesce=True,
        )
    if settings.hotel_places_batch > 0:
        scheduler.add_job(
            run_hotel_places,
            trigger="interval",
            minutes=20,
            id="hotel_places",
            name="Hotel beach/transfer (OpenStreetMap)",
            replace_existing=True,
            next_run_time=now + timedelta(minutes=3),
            max_instances=1,
            coalesce=True,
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


def configure_flight_jobs() -> None:
    """Flight fares collection (Loty), only when a Travelpayouts token is set."""
    now = datetime.now(UTC)
    if settings.flights_enabled:
        scheduler.add_job(
            run_flight_collection,
            trigger="interval",
            minutes=settings.flights_interval_minutes,
            id="flights_collect",
            name="Flights collect",
            replace_existing=True,
            next_run_time=now + timedelta(seconds=40),
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )
        logger.info("Scheduler: flights every %d minutes", settings.flights_interval_minutes)


def start_scheduler() -> None:
    if not settings.scheduler_enabled:
        logger.info("Scheduler disabled (SCHEDULER_ENABLED=false)")
        return
    configure_scheduler()
    configure_flight_jobs()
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
