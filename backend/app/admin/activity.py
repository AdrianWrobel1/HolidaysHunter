"""What the background work did: job runs, per provider x country import results,
recent warnings/errors from the logs, Telegram deliveries.

Everything lives in memory (cheap, no migration). Job runs and import results are also
saved to app_settings (best effort), so the panel still shows the last runs after a
restart. Logs and counters start empty after a restart.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

STARTED_AT = datetime.now(UTC)

JOB_LOG_KEY = "admin_job_log"
IMPORT_STATUS_KEY = "admin_import_status"
DISABLED_PROVIDERS_KEY = "admin_disabled_providers"

MAX_RUNS = 200
MAX_LOG_RECORDS = 300

# Telegram bot tokens look like 123456789:AA...; they can end up in exception texts (URLs).
_TOKEN_RE = re.compile(r"bot\d{5,}:[A-Za-z0-9_-]{20,}")
_SECRET_KV_RE = re.compile(r"(?i)(password|token|secret|api_key|apikey)=([^&\s'\"]+)")


def redact(text: str) -> str:
    text = _TOKEN_RE.sub("bot***", text)
    return _SECRET_KV_RE.sub(r"\1=***", text)


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- job runs


@dataclass
class JobRun:
    job_id: str
    started_at: str
    finished_at: str | None = None
    duration_s: float | None = None
    status: str = "running"  # running | ok | error | skipped
    trigger: str = "scheduler"  # scheduler | manual
    summary: str | None = None
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


_runs: deque[JobRun] = deque(maxlen=MAX_RUNS)
_running: dict[int, JobRun] = {}


def recent_runs(limit: int = 50, job_id: str | None = None) -> list[dict]:
    rows = [r for r in reversed(_runs) if job_id is None or r.job_id == job_id]
    running = [r for r in _running.values() if job_id is None or r.job_id == job_id]
    return [asdict(r) for r in [*running, *rows][:limit]]


def last_run(job_id: str) -> dict | None:
    for r in reversed(_runs):
        if r.job_id == job_id:
            return asdict(r)
    return None


def running_jobs() -> list[dict]:
    return [asdict(r) for r in _running.values()]


class RunHandle:
    """Lets a job add a summary/details or mark itself skipped."""

    def __init__(self, run: JobRun) -> None:
        self._run = run

    def summary(self, text: str) -> None:
        self._run.summary = text

    def details(self, **values: Any) -> None:
        self._run.details.update(values)

    def skipped(self, reason: str) -> None:
        self._run.status = "skipped"
        self._run.summary = reason

    def failed(self, reason: str) -> None:
        self._run.status = "error"
        self._run.error = redact(reason)[:2000]


_manual_triggers: set[str] = set()


def mark_manual(job_id: str) -> None:
    """The next run of this job was started from the panel."""
    _manual_triggers.add(job_id)


@asynccontextmanager
async def track(job_id: str, trigger: str | None = None) -> AsyncIterator[RunHandle]:
    """Record one run of a background job. Re-raises exceptions after recording them."""
    if trigger is None:
        trigger = "manual" if job_id in _manual_triggers else "scheduler"
        _manual_triggers.discard(job_id)
    run = JobRun(job_id=job_id, started_at=_now().isoformat(), trigger=trigger)
    key = id(run)
    _running[key] = run
    t0 = time.monotonic()
    handle = RunHandle(run)
    try:
        yield handle
        if run.status == "running":
            run.status = "ok"
    except Exception as exc:
        run.status = "error"
        run.error = redact("".join(traceback.format_exception_only(type(exc), exc)).strip())[:2000]
        raise
    finally:
        run.finished_at = _now().isoformat()
        run.duration_s = round(time.monotonic() - t0, 1)
        _running.pop(key, None)
        _runs.append(run)
        await _persist()


# --------------------------------------------------------------------------- imports


@dataclass
class ImportResult:
    provider: str
    country: str
    party: str | None
    at: str
    ok: bool
    fetched: int | None = None
    new: int | None = None
    updated: int | None = None
    skipped: int | None = None
    error: str | None = None
    duration_s: float | None = None
    last_ok_at: str | None = None
    consecutive_failures: int = 0


_imports: dict[str, ImportResult] = {}


def record_import(
    provider: str,
    country: str,
    party: str | None,
    ok: bool,
    stats: dict | None,
    error: str | None,
    duration_s: float,
) -> None:
    key = f"{provider}|{country}|{party or ''}"
    prev = _imports.get(key)
    stats = stats or {}
    now = _now().isoformat()
    _imports[key] = ImportResult(
        provider=provider,
        country=country,
        party=party,
        at=now,
        ok=ok,
        fetched=stats.get("fetched"),
        new=stats.get("new"),
        updated=stats.get("updated"),
        skipped=stats.get("skipped"),
        error=redact(error)[:1000] if error else None,
        duration_s=round(duration_s, 1),
        last_ok_at=now if ok else (prev.last_ok_at if prev else None),
        consecutive_failures=0 if ok else (prev.consecutive_failures + 1 if prev else 1),
    )


def import_results(provider: str | None = None) -> list[dict]:
    rows = [r for r in _imports.values() if provider is None or r.provider == provider]
    return [asdict(r) for r in sorted(rows, key=lambda r: (r.provider, r.country, r.party or ""))]


# --------------------------------------------------------------------------- logs


@dataclass
class LogRecord:
    at: str
    level: str
    logger: str
    message: str


_logs: deque[LogRecord] = deque(maxlen=MAX_LOG_RECORDS)


class PanelLogHandler(logging.Handler):
    """Keeps the latest warnings and errors for the panel."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                exc = record.exc_info[1]
                msg += "\n" + "".join(traceback.format_exception_only(type(exc), exc)).strip()
            _logs.append(
                LogRecord(
                    at=datetime.fromtimestamp(record.created, UTC).isoformat(),
                    level=record.levelname,
                    logger=record.name,
                    message=redact(msg)[:3000],
                )
            )
        except Exception:  # a log handler must never raise
            pass


_handler: PanelLogHandler | None = None


def install_log_handler() -> None:
    global _handler
    if _handler is not None:
        return
    _handler = PanelLogHandler(level=logging.WARNING)
    logging.getLogger().addHandler(_handler)


def recent_logs(limit: int = 100, level: str | None = None) -> list[dict]:
    rows = list(reversed(_logs))
    if level == "ERROR":
        rows = [r for r in rows if r.level in ("ERROR", "CRITICAL")]
    return [asdict(r) for r in rows[:limit]]


def log_counts(since: datetime) -> dict[str, int]:
    out = {"warnings": 0, "errors": 0}
    cutoff = since.isoformat()
    for r in _logs:
        if r.at < cutoff:
            continue
        if r.level in ("ERROR", "CRITICAL"):
            out["errors"] += 1
        elif r.level == "WARNING":
            out["warnings"] += 1
    return out


def clear_logs() -> None:
    _logs.clear()


# --------------------------------------------------------------------------- telegram


telegram_stats: dict[str, Any] = {"sent": 0, "failed": 0, "last_sent_at": None, "last_error_at": None}


def record_telegram(ok: bool) -> None:
    if ok:
        telegram_stats["sent"] += 1
        telegram_stats["last_sent_at"] = _now().isoformat()
    else:
        telegram_stats["failed"] += 1
        telegram_stats["last_error_at"] = _now().isoformat()


# --------------------------------------------------------------------------- persistence


async def _persist() -> None:
    """Save job runs and import results so they survive a restart. Never raises."""
    try:
        from app.database.session import async_session_factory
        from app.enrichment.store import upsert
        from app.models.enrichment import AppSetting

        async with async_session_factory() as session:
            await upsert(session, AppSetting, "key", {"key": JOB_LOG_KEY, "value": {"runs": [asdict(r) for r in _runs]}})
            await upsert(
                session, AppSetting, "key",
                {"key": IMPORT_STATUS_KEY, "value": {"imports": [asdict(r) for r in _imports.values()]}},
            )
            await session.commit()
    except Exception as exc:
        logger.debug("Panel: could not save job log: %s", exc)


async def restore() -> None:
    """Load the saved job runs and import results (at startup). Never raises."""
    try:
        from sqlalchemy import select

        from app.database.session import async_session_factory
        from app.models.enrichment import AppSetting

        async with async_session_factory() as session:
            rows = (
                await session.execute(
                    select(AppSetting.key, AppSetting.value).where(AppSetting.key.in_([JOB_LOG_KEY, IMPORT_STATUS_KEY]))
                )
            ).all()
        values = {k: v for k, v in rows}
        if not _runs:
            for raw in (values.get(JOB_LOG_KEY) or {}).get("runs", [])[-MAX_RUNS:]:
                try:
                    run = JobRun(**raw)
                except TypeError:
                    continue
                if run.status == "running":  # the process stopped mid-run
                    run.status = "error"
                    run.error = "Przerwane (restart aplikacji)"
                _runs.append(run)
        if not _imports:
            for raw in (values.get(IMPORT_STATUS_KEY) or {}).get("imports", []):
                try:
                    r = ImportResult(**raw)
                except TypeError:
                    continue
                _imports[f"{r.provider}|{r.country}|{r.party or ''}"] = r
    except Exception as exc:
        logger.debug("Panel: could not restore job log: %s", exc)


def reset_for_tests() -> None:
    _runs.clear()
    _running.clear()
    _imports.clear()
    _logs.clear()
    _manual_triggers.clear()
    telegram_stats.update({"sent": 0, "failed": 0, "last_sent_at": None, "last_error_at": None})
