"""Control panel (Panel administracyjny): status of everything that runs in the background.

One overview endpoint feeds the /admin screen; the rest are manual actions
(run a job now, pause/resume it, import one agency, switch an agency off,
send a Telegram test message, clear the error list).
"""

from __future__ import annotations

import asyncio
import os
import platform
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import activity
from app.admin.providers import load_disabled_providers, set_provider_enabled
from app.core.config import settings
from app.database.session import get_session
from app.models.alert_event import AlertEvent
from app.models.enums import Provider
from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.models.watchlist import AlertTimeline
from app.notifications.telegram_bot import telegram_bot_listener
from app.scheduler import scheduler as sched
from app.services.app_settings_service import load_import_settings

router = APIRouter(prefix="/api/admin", tags=["Panel administracyjny"])

_background: set[asyncio.Task] = set()

# What every background job does, in plain Polish (shown in the panel).
JOB_INFO: dict[str, tuple[str, str]] = {
    "hot_refresh": ("Szybkie odświeżanie", "Co 30 min odświeża bliskie wyjazdy i obserwowane oferty."),
    "link_watch_check": ("Wklejone linki", "Co godzinę sprawdza ceny ofert z „Wklej link”."),
    "trip_watch": ("Kupione wyjazdy i raport", "Co godzinę: ochrona ceny kupionych wyjazdów, niedzielny raport."),
    "hotel_places": ("Plaża i transfer", "Co 20 min dociąga z OpenStreetMap odległość do plaży i lotniska."),
    "flights_collect": ("Loty", "Najtańsze loty z Twoich lotnisk i alerty lotów."),
    "rescore_all": ("Przeliczenie ocen", "Raz po starcie przelicza ocenę okazji wszystkich ofert."),
    "apply_saved_interval": ("Wczytanie ustawień", "Raz po starcie ustawia częstotliwość importu z Ustawień."),
    "data_retention": ("Sprzątanie danych", "Raz dziennie usuwa stare, niepotrzebne dane."),
    "full_import": ("Pełny import (ręczny)", "Wszystkie biura × wszystkie kraje, uruchomiony przyciskiem."),
}


def _job_info(job_id: str) -> tuple[str, str]:
    if job_id.startswith("import_"):
        provider = job_id.removeprefix("import_")
        return f"Import {provider}", "Pobiera oferty z biura dla wszystkich krajów z Ustawień."
    return JOB_INFO.get(job_id, (job_id, ""))


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _memory_mb() -> float | None:
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def _jobs() -> list[dict]:
    jobs: list[dict] = []
    if sched.scheduler.running:
        for job in sched.scheduler.get_jobs():
            name, description = _job_info(job.id)
            jobs.append(
                {
                    "id": job.id,
                    "name": name,
                    "description": description,
                    "next_run_at": _iso(job.next_run_time),
                    "paused": job.next_run_time is None,
                    "trigger": str(job.trigger),
                    "last_run": activity.last_run(job.id),
                }
            )
    seen = {j["id"] for j in jobs}
    # One-off jobs (rescore at startup, manual full import) are gone from the scheduler
    # after they run; show them while their last run is known.
    for run in activity.recent_runs(limit=activity.MAX_RUNS):
        if run["job_id"] in seen:
            continue
        seen.add(run["job_id"])
        name, description = _job_info(run["job_id"])
        jobs.append(
            {
                "id": run["job_id"],
                "name": name,
                "description": description,
                "next_run_at": None,
                "paused": False,
                "trigger": "jednorazowe",
                "last_run": activity.last_run(run["job_id"]) or run,
            }
        )
    running = {r["job_id"] for r in activity.running_jobs()}
    for j in jobs:
        j["running"] = j["id"] in running
    return sorted(jobs, key=lambda j: (not j["id"].startswith("import_"), j["id"]))


def _provider_health(
    provider: str,
    disabled: bool,
    offers: int,
    last_seen: datetime | None,
    interval_minutes: int,
    results: list[dict],
) -> tuple[str, str]:
    """(status, why) — ok | warn | error | off | unknown."""
    if disabled:
        return "off", "Wyłączone w panelu: import automatyczny pomija to biuro."
    main = [r for r in results if not r["party"]]
    failing = [r for r in main if not r["ok"]]
    if main and len(failing) == len(main):
        worst = max(r["consecutive_failures"] for r in failing)
        return "error", f"Ostatni import nie udał się w żadnym kraju ({worst}× z rzędu)."
    if any(r["consecutive_failures"] >= 3 for r in failing):
        names = ", ".join(r["country"] for r in failing if r["consecutive_failures"] >= 3)
        return "warn", f"Od kilku importów nie działa: {names}."
    if failing:
        return "warn", f"Ostatnio nie udało się: {', '.join(r['country'] for r in failing)}."
    if main and sum(r["fetched"] or 0 for r in main) == 0:
        return "warn", "Import działa, ale biuro nie zwróciło ani jednej oferty."
    stale_after = timedelta(minutes=interval_minutes * 2 + 60)
    if last_seen and datetime.now(UTC) - last_seen > stale_after:
        return "warn", "Oferty dawno nieodświeżane."
    if not main and not offers:
        return "unknown", "Jeszcze nie było importu od uruchomienia."
    return "ok", "Działa."


async def _table_stats(session: AsyncSession) -> dict:
    try:
        size = (await session.execute(text("SELECT pg_database_size(current_database())"))).scalar_one()
        rows = (
            await session.execute(
                text(
                    "SELECT relname, n_live_tup, pg_total_relation_size(relid) "
                    "FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 15"
                )
            )
        ).all()
    except Exception:
        return {"size_bytes": None, "tables": []}
    try:
        version = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    except Exception:
        await session.rollback()
        version = None
    return {
        "size_bytes": int(size),
        "migration": version,
        "tables": [{"name": n, "rows": int(r), "size_bytes": int(b)} for n, r, b in rows],
    }


@router.get("/overview")
async def overview(session: AsyncSession = Depends(get_session)) -> dict:
    now = datetime.now(UTC)
    day_ago, week_ago = now - timedelta(days=1), now - timedelta(days=7)
    available = Offer.is_available.is_(True)

    total, available_count, new_24h, seen_24h, gone_30d = (
        await session.execute(
            select(
                func.count(Offer.id),
                func.count(Offer.id).filter(available),
                func.count(Offer.id).filter(Offer.first_seen_at >= day_ago),
                func.count(Offer.id).filter(Offer.last_seen_at >= day_ago),
                func.count(Offer.id).filter(
                    Offer.is_available.is_(False), Offer.last_seen_at < now - timedelta(days=30)
                ),
            )
        )
    ).one()
    price_points = (await session.execute(select(func.count(PriceHistory.id)))).scalar_one()

    per_provider = {
        p: (n, a, ts, new)
        for p, n, a, ts, new in (
            await session.execute(
                select(
                    Offer.provider,
                    func.count(Offer.id),
                    func.count(Offer.id).filter(available),
                    func.max(Offer.last_seen_at),
                    func.count(Offer.id).filter(Offer.first_seen_at >= day_ago),
                ).group_by(Offer.provider)
            )
        ).all()
    }

    alerts_24h, alerts_7d, last_alert = (
        await session.execute(
            select(
                func.count(AlertEvent.id).filter(AlertEvent.triggered_at >= day_ago),
                func.count(AlertEvent.id).filter(AlertEvent.triggered_at >= week_ago),
                func.max(AlertEvent.triggered_at),
            )
        )
    ).one()
    timeline = (
        await session.execute(
            select(AlertTimeline.notification_status, func.count(AlertTimeline.id))
            .where(AlertTimeline.timestamp >= week_ago)
            .group_by(AlertTimeline.notification_status)
        )
    ).all()

    cfg = await load_import_settings(session)
    disabled = await load_disabled_providers(session)

    providers = []
    for provider in Provider:
        n, a, ts, new = per_provider.get(provider.value, (0, 0, None, 0))
        results = activity.import_results(provider.value)
        status, why = _provider_health(provider.value, provider.value in disabled, a, ts, cfg.interval_minutes, results)
        last_ok = max((r["last_ok_at"] for r in results if r["last_ok_at"]), default=None)
        providers.append(
            {
                "provider": provider.value,
                "enabled": provider.value not in disabled,
                "status": status,
                "status_reason": why,
                "offers_total": n,
                "offers_available": a,
                "new_24h": new,
                "last_seen_at": _iso(ts),
                "last_ok_import_at": last_ok,
                "imports": results,
            }
        )

    from app.services import qa_service

    db = await _table_stats(session)
    return {
        "generated_at": now.isoformat(),
        "system": {
            "started_at": activity.STARTED_AT.isoformat(),
            "uptime_s": int((now - activity.STARTED_AT).total_seconds()),
            "python": platform.python_version(),
            "host": platform.node(),
            "memory_mb": _memory_mb(),
            "version": os.environ.get("APP_VERSION") or os.environ.get("GIT_COMMIT"),
            "memory_caches": {
                "raw_payloads": len(qa_service._RAW_PAYLOAD_CACHE),
                "import_audit_records": len(qa_service._IMPORT_AUDIT_RECORDS),
            },
        },
        "config": {
            "auth": "off" if settings.auth_disabled else ("password" if settings.app_password else "none"),
            "scheduler_enabled": settings.scheduler_enabled,
            "scheduler_running": sched.scheduler.running,
            "import_paused": cfg.paused,
            "import_interval_minutes": cfg.interval_minutes,
            "import_countries": cfg.countries,
            "departure_cities": cfg.departure_cities,
            "telegram_mode": settings.resolved_telegram_mode,
            "gemini": bool(settings.gemini_api_key),
            "flights": settings.flights_enabled,
            "public_app_url": bool(settings.public_app_url),
        },
        "data": {
            "offers_total": total,
            "offers_available": available_count,
            "offers_unavailable": total - available_count,
            "new_24h": new_24h,
            "seen_24h": seen_24h,
            "gone_over_30d": gone_30d,
            "price_points": price_points,
        },
        "database": db,
        "alerts": {
            "events_24h": alerts_24h,
            "events_7d": alerts_7d,
            "last_event_at": _iso(last_alert),
            "timeline_7d": {status: n for status, n in timeline},
        },
        "telegram": {
            "configured": bool(settings.telegram_bot_token and settings.telegram_chat_id),
            "enabled": telegram_bot_listener.get_enabled(),
            "mode": settings.resolved_telegram_mode,
            "listener_running": bool(getattr(telegram_bot_listener, "_is_running", False)),
            "bot_username": getattr(telegram_bot_listener, "_bot_username", "") or None,
            **activity.telegram_stats,
        },
        "providers": providers,
        "import_running": sched.import_running(),
        "jobs": _jobs(),
        "runs": activity.recent_runs(limit=40),
        "log_counts_24h": activity.log_counts(day_ago),
    }


@router.get("/runs")
async def runs(limit: int = 100, job_id: str | None = None) -> list[dict]:
    return activity.recent_runs(limit=max(1, min(limit, activity.MAX_RUNS)), job_id=job_id)


@router.get("/logs")
async def logs(limit: int = 100, level: str | None = None) -> list[dict]:
    return activity.recent_logs(limit=max(1, min(limit, activity.MAX_LOG_RECORDS)), level=level)


@router.delete("/logs", status_code=204)
async def clear_logs() -> None:
    activity.clear_logs()


def _get_job(job_id: str):
    if not sched.scheduler.running:
        raise HTTPException(409, "Harmonogram nie działa (SCHEDULER_ENABLED=false).")
    job = sched.scheduler.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Nie ma takiego zadania.")
    return job


@router.post("/jobs/{job_id}/run")
async def run_job_now(job_id: str) -> dict:
    job = _get_job(job_id)
    if any(r["job_id"] == job_id for r in activity.running_jobs()):
        return {"ok": False, "message": f"{_job_info(job_id)[0]}: już trwa."}
    # Imports wait for each other on the import lock, so a started job simply queues.
    waits = job_id.startswith("import_") and sched.import_running()
    activity.mark_manual(job_id)
    job.modify(next_run_time=datetime.now(UTC))
    name = _job_info(job_id)[0]
    if waits:
        return {"ok": True, "message": f"{name}: w kolejce, ruszy po trwającym imporcie."}
    return {"ok": True, "message": f"{name}: uruchomione."}


@router.post("/jobs/{job_id}/pause")
async def pause_job(job_id: str) -> dict:
    _get_job(job_id).pause()
    return {"ok": True, "message": "Wstrzymane do ponownego uruchomienia aplikacji lub wznowienia."}


@router.post("/jobs/{job_id}/resume")
async def resume_job(job_id: str) -> dict:
    _get_job(job_id).resume()
    return {"ok": True, "message": "Wznowione."}


class ImportRequest(BaseModel):
    country: str | None = None


def _provider(value: str) -> Provider:
    try:
        return Provider(value)
    except ValueError:
        raise HTTPException(404, "Nie ma takiego biura.") from None


@router.post("/providers/{provider}/import", status_code=202)
async def import_provider_now(provider: str, body: ImportRequest | None = None) -> dict:
    p = _provider(provider)
    country = ((body.country or "").strip() or None) if body else None
    queued = sched.import_running()
    task = asyncio.create_task(sched.run_single_provider_import(p, country))
    _background.add(task)
    task.add_done_callback(_background.discard)
    where = country or "wszystkie kraje z Ustawień"
    msg = f"Import {p.value} ({where}) ruszył."
    if queued:
        msg = f"Import {p.value} ({where}) czeka w kolejce, bo trwa inny import."
    return {"ok": True, "message": msg}


class EnabledBody(BaseModel):
    enabled: bool


@router.put("/providers/{provider}/enabled")
async def provider_enabled(provider: str, body: EnabledBody, session: AsyncSession = Depends(get_session)) -> dict:
    p = _provider(provider)
    disabled = await set_provider_enabled(session, p, body.enabled)
    await session.commit()
    return {"provider": p.value, "enabled": p.value not in disabled}


@router.post("/telegram/test")
async def telegram_test() -> dict:
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        return {"ok": False, "message": "Telegram nie jest skonfigurowany (TELEGRAM_BOT_TOKEN i TELEGRAM_CHAT_ID w backend/.env)."}
    ok = await telegram_bot_listener.send_message(
        chat_id=settings.telegram_chat_id,
        text="✅ Test z panelu HolidaysHunter: powiadomienia działają.",
    )
    return {"ok": ok, "message": "Wysłane, sprawdź Telegram." if ok else "Nie udało się wysłać (szczegóły w „Błędy”)."}
