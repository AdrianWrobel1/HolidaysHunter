"""Control panel (/api/admin/*): job runs, import results, provider health and actions."""

import logging
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.admin import activity
from app.api.admin_panel import _provider_health
from app.core.config import settings
from app.database.base import Base
from app.main import app
from app.models.enrichment import AppSetting
from app.models.enums import Provider
from app.scheduler import scheduler as sched
from app.services.app_settings_service import IMPORT_KEY, ImportSettings, save_import_settings

KEYS = [activity.DISABLED_PROVIDERS_KEY, activity.JOB_LOG_KEY, activity.IMPORT_STATUS_KEY, IMPORT_KEY]


@pytest.fixture
async def session():
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        await s.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await s.commit()
        activity.reset_for_tests()
        yield s
        await s.rollback()
        await s.execute(delete(AppSetting).where(AppSetting.key.in_(KEYS)))
        await s.commit()
    activity.reset_for_tests()
    await engine.dispose()


@pytest.fixture
def client():
    return TestClient(app)


def test_redact_hides_bot_token_and_secrets():
    text = "POST https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/sendMessage?token=abc"
    out = activity.redact(text)
    assert "AAHdqTcv" not in out
    assert "token=***" in out


async def test_track_records_ok_error_and_skipped(session):
    async with activity.track("hot_refresh") as run:
        run.summary("3 pary")
    with pytest.raises(RuntimeError):
        async with activity.track("trip_watch"):
            raise RuntimeError("boom bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw")
    async with activity.track("import_tui") as run:
        run.skipped("Biuro wyłączone w panelu")

    runs = activity.recent_runs()
    assert [r["job_id"] for r in runs] == ["import_tui", "trip_watch", "hot_refresh"]
    assert runs[0]["status"] == "skipped"
    assert runs[1]["status"] == "error" and "AAHdqTcv" not in runs[1]["error"]
    assert runs[2]["status"] == "ok" and runs[2]["summary"] == "3 pary"
    assert runs[2]["duration_s"] is not None

    # survives a restart: saved to app_settings and restored
    activity.reset_for_tests()
    await activity.restore()
    assert [r["job_id"] for r in activity.recent_runs()] == ["import_tui", "trip_watch", "hot_refresh"]


async def test_manual_mark_applies_to_next_run_only(session):
    activity.mark_manual("hot_refresh")
    async with activity.track("hot_refresh"):
        pass
    async with activity.track("hot_refresh"):
        pass
    assert [r["trigger"] for r in activity.recent_runs()] == ["scheduler", "manual"]


def test_log_handler_keeps_warnings_and_redacts():
    activity.reset_for_tests()
    handler = activity.PanelLogHandler(level=logging.WARNING)
    log = logging.getLogger("test.panel")
    log.propagate = False  # the app's own panel handler may be on the root logger already
    log.addHandler(handler)
    try:
        log.info("not kept")
        log.warning("api_key=supersecret failed")
        try:
            raise ValueError("bad page")
        except ValueError:
            log.exception("import failed")
    finally:
        log.removeHandler(handler)
    logs = activity.recent_logs()
    assert [entry["level"] for entry in logs] == ["ERROR", "WARNING"]
    assert "ValueError: bad page" in logs[0]["message"]
    assert "supersecret" not in logs[1]["message"]
    assert activity.recent_logs(level="ERROR")[0]["level"] == "ERROR"


def test_provider_health_rules():
    ok = {"party": None, "ok": True, "consecutive_failures": 0, "fetched": 10, "country": "Grecja"}
    bad = {"party": None, "ok": False, "consecutive_failures": 3, "fetched": 0, "country": "Egipt"}
    assert _provider_health("tui", True, 5, None, 60, [ok])[0] == "off"
    assert _provider_health("tui", False, 0, None, 60, [])[0] == "unknown"
    assert _provider_health("tui", False, 5, None, 60, [ok])[0] == "ok"
    assert _provider_health("tui", False, 5, None, 60, [ok, bad])[0] == "warn"
    assert _provider_health("tui", False, 5, None, 60, [bad])[0] == "error"
    empty = ok | {"fetched": 0}
    assert _provider_health("tui", False, 5, None, 60, [empty])[0] == "warn"


async def test_failed_fetch_counts_as_failed_import(session, monkeypatch):
    await save_import_settings(session, ImportSettings(countries=["Egipt", "Grecja"], include_profile_countries=False))
    await session.commit()
    run_import = AsyncMock(side_effect=[{"fetched": 0, "error": "TimeoutError: page"}, {"fetched": 12, "new": 2}])
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.EXIM)

    results = {r["country"]: r for r in activity.import_results("exim")}
    assert results["Egipt"]["ok"] is False and results["Egipt"]["consecutive_failures"] == 1
    assert results["Grecja"]["ok"] is True and results["Grecja"]["new"] == 2
    run = activity.recent_runs()[0]
    assert run["job_id"] == "import_exim" and run["status"] == "ok" and run["summary"] == "1/2 krajów OK"


async def test_disabled_provider_is_skipped_by_scheduler(session, client, monkeypatch):
    await save_import_settings(session, ImportSettings(countries=["Egipt"], include_profile_countries=False))
    await session.commit()
    r = client.put("/api/admin/providers/tui/enabled", json={"enabled": False})
    assert r.status_code == 200 and r.json() == {"provider": "tui", "enabled": False}

    run_import = AsyncMock()
    monkeypatch.setattr(sched, "run_import", run_import)
    await sched.run_provider_import(Provider.TUI)
    run_import.assert_not_awaited()
    assert activity.recent_runs()[0]["status"] == "skipped"

    # other agencies still run
    await sched.run_provider_import(Provider.ITAKA)
    assert run_import.await_count >= 1

    assert client.put("/api/admin/providers/tui/enabled", json={"enabled": True}).json()["enabled"] is True
    assert client.put("/api/admin/providers/nope/enabled", json={"enabled": True}).status_code == 404


async def test_overview_lists_every_provider(session, client):
    r = client.put("/api/admin/providers/grecos/enabled", json={"enabled": False})
    assert r.status_code == 200
    activity.record_import("tui", "Grecja", None, ok=False, stats=None, error="boom", duration_s=1)

    r = client.get("/api/admin/overview")
    assert r.status_code == 200, r.text
    body = r.json()
    providers = {p["provider"]: p for p in body["providers"]}
    assert set(providers) == {p.value for p in Provider}
    assert providers["grecos"]["status"] == "off" and providers["grecos"]["enabled"] is False
    assert providers["tui"]["status"] == "error"
    assert body["database"]["size_bytes"] > 0
    assert {"offers_total", "offers_available", "new_24h", "price_points"} <= set(body["data"])
    assert body["telegram"]["configured"] in (True, False)
    assert body["config"]["scheduler_running"] is False


def test_job_actions_need_running_scheduler(client):
    assert client.post("/api/admin/jobs/hot_refresh/run").status_code == 409


async def test_job_actions_with_scheduler(monkeypatch):
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    test_sched = AsyncIOScheduler()
    monkeypatch.setattr(sched, "scheduler", test_sched)
    test_sched.add_job(AsyncMock(), trigger="interval", minutes=30, id="hot_refresh")
    test_sched.start(paused=True)
    try:
        from app.api import admin_panel

        assert (await admin_panel.pause_job("hot_refresh"))["ok"]
        assert test_sched.get_job("hot_refresh").next_run_time is None
        assert (await admin_panel.resume_job("hot_refresh"))["ok"]
        assert (await admin_panel.run_job_now("hot_refresh"))["ok"]
        # an import requested while another import runs is queued, not dropped
        test_sched.add_job(AsyncMock(), trigger="interval", minutes=60, id="import_tui")
        await sched._import_lock.acquire()
        try:
            r = await admin_panel.run_job_now("import_tui")
        finally:
            sched._import_lock.release()
        assert r["ok"] and "kolejce" in r["message"]
        assert test_sched.get_job("import_tui").next_run_time is not None
        jobs = {j["id"]: j for j in admin_panel._jobs()}
        assert jobs["hot_refresh"]["name"] == "Szybkie odświeżanie"
        assert jobs["hot_refresh"]["paused"] is False
        with pytest.raises(Exception):
            await admin_panel.run_job_now("missing")
    finally:
        test_sched.shutdown(wait=False)


def test_telegram_test_without_config(client, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    r = client.post("/api/admin/telegram/test")
    assert r.status_code == 200 and r.json()["ok"] is False


def test_logs_endpoints(client):
    activity.reset_for_tests()
    logging.getLogger("x").warning("visible?")  # root handler only when installed by lifespan
    assert client.get("/api/admin/logs").status_code == 200
    assert client.delete("/api/admin/logs").status_code == 204
    assert client.get("/api/admin/logs").json() == []
