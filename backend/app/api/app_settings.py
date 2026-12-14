"""Settings editable from the app: import scope, alert thresholds, and a status overview."""

import asyncio
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.core.config import DEFAULT_IMPORT_COUNTRIES, settings
from app.database.session import get_session
from app.models.offer import Offer
from app.scheduler import scheduler as sched
from app.services.app_settings_service import (
    AlertSettings,
    ImportSettings,
    UserPreferences,
    load_alert_settings,
    load_import_settings,
    load_preferences,
    save_alert_settings,
    save_import_settings,
    save_preferences,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])

# Countries offered in the picker besides those already in the database.
SUGGESTED_COUNTRIES = [
    *DEFAULT_IMPORT_COUNTRIES.split(","),
    "Portugalia", "Włochy", "Malta", "Czarnogóra", "Maroko", "Zjednoczone Emiraty Arabskie",
    "Tajlandia", "Dominikana", "Meksyk", "Kenia", "Zanzibar", "Wyspy Kanaryjskie", "Madera",
]
SUGGESTED_AIRPORTS = [
    "Warszawa", "Katowice", "Kraków", "Gdańsk", "Wrocław", "Poznań", "Łódź", "Rzeszów",
    "Lublin", "Bydgoszcz", "Szczecin", "Olsztyn", "Zielona Góra", "Radom",
]

_background: set[asyncio.Task] = set()


@router.get("/import", response_model=ImportSettings)
async def get_import_settings(session: AsyncSession = Depends(get_session)):
    return await load_import_settings(session)


@router.put("/import", response_model=ImportSettings)
async def put_import_settings(body: ImportSettings, session: AsyncSession = Depends(get_session)):
    previous = await load_import_settings(session)
    saved = await save_import_settings(session, body)
    await session.commit()
    if saved.interval_minutes != previous.interval_minutes:
        sched.reschedule_imports(saved.interval_minutes)
    return saved


@router.get("/import/options")
async def import_options(session: AsyncSession = Depends(get_session)) -> dict:
    """Countries and airports to choose from: suggestions plus whatever is already in the data."""
    countries = (await session.execute(select(Offer.country).distinct())).scalars().all()
    airports = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
    return {
        "countries": sorted({*SUGGESTED_COUNTRIES, *[c for c in countries if c]}),
        "departure_cities": sorted({*SUGGESTED_AIRPORTS, *[canonical_airport(a) for a in airports if a]}),
        "env_defaults": {
            "countries": settings.import_country_list,
            "departure_cities": settings.import_departure_city_list,
            "interval_minutes": settings.import_interval_minutes,
        },
    }


@router.post("/import/run", status_code=202)
async def run_import_now() -> dict:
    """Start a full import in the background (all providers x configured countries)."""
    if sched.import_running():
        return {"started": False, "message": "Import już trwa, poczekaj aż się skończy."}
    task = asyncio.create_task(sched.run_full_import())
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"started": True, "message": "Import ruszył. Nowe oferty pojawią się w ciągu kilkunastu minut."}


@router.get("/alerts", response_model=AlertSettings)
async def get_alert_settings(session: AsyncSession = Depends(get_session)):
    return await load_alert_settings(session)


@router.put("/alerts", response_model=AlertSettings)
async def put_alert_settings(body: AlertSettings, session: AsyncSession = Depends(get_session)):
    saved = await save_alert_settings(session, body)
    await session.commit()
    return saved


@router.get("/preferences", response_model=UserPreferences)
async def get_preferences(session: AsyncSession = Depends(get_session)):
    """Answers from the start wizard (what "Okazje" shows)."""
    return await load_preferences(session)


@router.put("/preferences", response_model=UserPreferences)
async def put_preferences(body: UserPreferences, session: AsyncSession = Depends(get_session)):
    saved = await save_preferences(session, body)
    await session.commit()
    return saved


@router.get("/status")
async def status(session: AsyncSession = Depends(get_session)) -> dict:
    """Overview for the settings screen: how much data there is and when it was last refreshed."""
    available = Offer.is_available.is_(True)
    total, available_count, last_seen, scored = (
        await session.execute(
            select(
                func.count(Offer.id),
                func.count(Offer.id).filter(available),
                func.max(Offer.last_seen_at),
                func.count(Offer.id).filter(available, Offer.deal_score.is_not(None)),
            )
        )
    ).one()
    per_provider = (
        await session.execute(
            select(Offer.provider, func.count(Offer.id), func.max(Offer.last_seen_at))
            .where(available)
            .group_by(Offer.provider)
            .order_by(Offer.provider)
        )
    ).all()
    per_country = (
        await session.execute(
            select(Offer.country, func.count(Offer.id))
            .where(available)
            .group_by(Offer.country)
            .order_by(func.count(Offer.id).desc())
        )
    ).all()
    return {
        "offers_total": total,
        "offers_available": available_count,
        "offers_scored": scored,
        "last_seen_at": last_seen.isoformat() if last_seen else None,
        "providers": [
            {"provider": p, "offers": n, "last_seen_at": ts.isoformat() if ts else None}
            for p, n, ts in per_provider
        ],
        "countries": [{"country": c, "offers": n} for c, n in per_country],
        "scheduler": {
            "enabled": settings.scheduler_enabled,
            "running": sched.scheduler.running,
            "import_running": sched.import_running(),
            "next_runs": sched.next_import_runs(),
        },
        "telegram_configured": bool(settings.telegram_bot_token and settings.telegram_chat_id),
        "auth_disabled": settings.auth_disabled,
    }


@router.get("/storage")
async def storage(session: AsyncSession = Depends(get_session)) -> dict:
    """How big the database is, what fills it and when it was last tidied."""
    from app.maintenance.retention import storage_report

    return await storage_report(session)


@router.post("/storage/cleanup")
async def storage_cleanup(dry_run: bool = True, session: AsyncSession = Depends(get_session)) -> dict:
    """Run the daily clean-up now. ``dry_run=true`` (default) only counts what would go."""
    from app.maintenance.retention import run_retention, vacuum_after

    report = await run_retention(session, dry_run=dry_run)
    await vacuum_after(report)
    return report.to_json()
