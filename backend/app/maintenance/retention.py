"""Data retention: keeps the database tidy without losing what the deal model learns from.

Runs once a day from the scheduler (and on demand from Ustawienia → Dane). Every step is a
plain SQL statement, safe to repeat, and reports how many rows it touched. With
``dry_run=True`` nothing is changed and the counts say what *would* happen.

What is kept on purpose
- price history of every offer that may still matter for statistics (best time to buy,
  forecast, "same month last year"): it is already stored only when the price changes;
- offers somebody cares about: on the watchlist, bought (Moje wyjazdy), behind a pasted link
  or in a shared plan ("protected" below) are never slimmed or deleted;
- swipes (taste model), shared plans, settings, hotel facts.

What is cleaned
1. ``departed``        offers whose departure date passed but were never marked (their country
                       left the import scope) are marked unavailable/departed;
2. ``legacy_ids``      Rainbow / Wakacje.pl rows from before the Dec 2026 parser fix (old
                       external_id, prices x0.5 / x2) — they are wrong and skew statistics;
3. ``legacy_glitches`` price history rows from before that fix that match a known parser bug
                       exactly: x2 / x0.5 (±5 %) for Rainbow / Wakacje.pl, x100 grosze for any;
4. ``history_dupes``   price history rows identical to the previous row of the same offer;
5. ``slimmed``         offers gone for > ``retention_slim_after_days``: deal details and price
                       check details (large JSON, recomputed if the offer comes back) are cleared;
6. ``archived``        offers that departed > ``retention_offer_keep_days`` ago are summarised
                       into ``offer_price_archive`` and deleted with their history;
7. logs                alert timeline / alert events / offer events / flight alert notices /
                       saved-search notices for departed offers / price checks of switched-off
                       pasted links older than their limits.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

logger = logging.getLogger(__name__)

LAST_RUN_KEY = "retention_last_run"

# Rainbow and Wakacje.pl ids before the parser rewrite (commit 2851585, deployed Dec 11 2026).
LEGACY_ID_RULES = {"rainbow": "rpl:%", "wakacje_pl": "wak:%"}
# Price history recorded before this moment came from the old parsers.
LEGACY_DATA_CUTOFF = datetime(2026, 12, 11, tzinfo=UTC)
# Only the exact signatures of the old parser bugs count as glitches, never a big price
# move alone: per-person vs total (x2 / x0.5, Rainbow and Wakacje.pl) within 5 %, and
# grosze vs złote (x100) for any agency.
HALF_DOUBLE_PROVIDERS = ("rainbow", "wakacje_pl")
DOUBLE_RANGE = (1.9, 2.1)
HALF_RANGE = (0.476, 0.526)
GROSZE_HIGH = 50.0
GROSZE_LOW = 0.02
# VACUUM ANALYZE a table after deleting at least this many rows from it.
VACUUM_MIN_ROWS = 1000

_PROTECTED = """
    o.id NOT IN (SELECT offer_id FROM offer_watchlists)
    AND o.id NOT IN (SELECT offer_id FROM link_watches WHERE offer_id IS NOT NULL)
    AND o.id NOT IN (SELECT offer_id FROM shared_plan_items WHERE offer_id IS NOT NULL)
    AND NOT (o.id::text = ANY(:purchased))
"""


@dataclass
class RetentionReport:
    dry_run: bool
    started_at: datetime
    finished_at: datetime | None = None
    counts: dict[str, int] = field(default_factory=dict)
    vacuumed: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def to_json(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "counts": self.counts,
            "total": self.total,
            "vacuumed": self.vacuumed,
            "error": self.error,
        }


async def _purchased_ids(session: AsyncSession) -> list[str]:
    from app.trips.store import load_purchases

    # If the purchases blob can't be read this raises, so nothing bought is ever deleted.
    return [p.offer_id for p in (await load_purchases(session)).items if p.offer_id]


def _p(sql: str, **params: Any):
    stmt = text(sql)
    if "purchased" in params:
        stmt = stmt.bindparams(bindparam("purchased", type_=ARRAY(String)))
    return stmt, params


async def _run(session: AsyncSession, dry_run: bool, count_sql: str, change_sql: str, **params: Any) -> int:
    """Count with ``count_sql``; when not a dry run, execute ``change_sql`` and return its rowcount."""
    if dry_run:
        stmt, p = _p(count_sql, **params)
        return int((await session.execute(stmt, p)).scalar() or 0)
    stmt, p = _p(change_sql, **params)
    res = await session.execute(stmt, p)
    return int(res.rowcount or 0)


async def mark_departed(session: AsyncSession, today: date, now: datetime, dry_run: bool) -> int:
    where = "is_available AND departure_date < :today"
    return await _run(
        session,
        dry_run,
        f"SELECT count(*) FROM offers WHERE {where}",
        f"""UPDATE offers SET is_available = false, availability_status = 'departed',
                unavailable_since = COALESCE(unavailable_since, :now), updated_at = :now
            WHERE {where}""",
        today=today,
        now=now,
    )


async def delete_legacy_ids(session: AsyncSession, purchased: list[str], dry_run: bool) -> int:
    rules = " OR ".join(
        f"(o.provider = '{prov}' AND o.external_id NOT LIKE '{pattern}')" for prov, pattern in LEGACY_ID_RULES.items()
    )
    where = f"({rules}) AND {_PROTECTED}"
    return await _run(
        session,
        dry_run,
        f"SELECT count(*) FROM offers o WHERE {where}",
        f"DELETE FROM offers o WHERE {where}",
        purchased=purchased,
    )


async def delete_legacy_glitches(session: AsyncSession, dry_run: bool) -> int:
    """Pre-fix price rows that match a known parser bug against the corrected price.

    Reference = first row of the same product recorded after the fix, or the offer's current
    price when its product did not change. A genuine price move (even -50 %) of another
    agency, or across a product change, is never touched.
    """
    providers = ", ".join(f"'{p}'" for p in HALF_DOUBLE_PROVIDERS)
    bad = f"""
        SELECT id FROM (
            SELECT ph.id, o.provider,
                   ph.price_per_person / NULLIF(COALESCE(ref.price_per_person,
                       CASE WHEN ph.product_fp IS NULL OR o.product_fp IS NULL
                                 OR ph.product_fp = o.product_fp
                            THEN o.price_per_person END), 0) AS ratio
            FROM price_history ph
            JOIN offers o ON o.id = ph.offer_id
            LEFT JOIN LATERAL (
                SELECT p2.price_per_person FROM price_history p2
                WHERE p2.offer_id = ph.offer_id AND p2.recorded_at >= :cutoff
                  AND (ph.product_fp IS NULL OR p2.product_fp IS NULL OR p2.product_fp = ph.product_fp)
                ORDER BY p2.recorded_at LIMIT 1
            ) ref ON true
            WHERE ph.recorded_at < :cutoff
        ) r
        WHERE ratio IS NOT NULL AND (
            ratio >= :grosze_high OR ratio <= :grosze_low
            OR (provider IN ({providers}) AND (
                ratio BETWEEN :dbl_lo AND :dbl_hi OR ratio BETWEEN :half_lo AND :half_hi)))
    """
    params = {
        "cutoff": LEGACY_DATA_CUTOFF,
        "grosze_high": GROSZE_HIGH,
        "grosze_low": GROSZE_LOW,
        "dbl_lo": DOUBLE_RANGE[0],
        "dbl_hi": DOUBLE_RANGE[1],
        "half_lo": HALF_RANGE[0],
        "half_hi": HALF_RANGE[1],
    }
    return await _run(
        session,
        dry_run,
        f"SELECT count(*) FROM ({bad}) x",
        f"DELETE FROM price_history WHERE id IN ({bad})",
        **params,
    )


async def delete_history_dupes(session: AsyncSession, dry_run: bool) -> int:
    dupes = """
        SELECT id FROM (
            SELECT id, price_per_person, price_total, product_fp,
                   lag(price_per_person) OVER w AS prev_pp,
                   lag(price_total) OVER w AS prev_total,
                   lag(product_fp) OVER w AS prev_fp,
                   row_number() OVER w AS rn
            FROM price_history
            WINDOW w AS (PARTITION BY offer_id ORDER BY recorded_at, id)
        ) h
        WHERE rn > 1 AND price_per_person = prev_pp AND price_total = prev_total
          AND product_fp IS NOT DISTINCT FROM prev_fp
    """
    return await _run(
        session,
        dry_run,
        f"SELECT count(*) FROM ({dupes}) x",
        f"DELETE FROM price_history WHERE id IN ({dupes})",
    )


async def slim_gone_offers(session: AsyncSession, purchased: list[str], now: datetime, dry_run: bool) -> int:
    where = f"""NOT o.is_available AND o.unavailable_since < :before
        AND (o.deal_details IS NOT NULL OR o.price_check_details IS NOT NULL)
        AND {_PROTECTED}"""
    return await _run(
        session,
        dry_run,
        f"SELECT count(*) FROM offers o WHERE {where}",
        f"UPDATE offers o SET deal_details = NULL, price_check_details = NULL WHERE {where}",
        before=now - timedelta(days=settings.retention_slim_after_days),
        purchased=purchased,
    )


async def archive_old_offers(session: AsyncSession, purchased: list[str], today: date, dry_run: bool) -> int:
    where = f"o.departure_date < :before AND {_PROTECTED}"
    params = {"before": today - timedelta(days=settings.retention_offer_keep_days), "purchased": purchased}
    if dry_run:
        stmt, p = _p(f"SELECT count(*) FROM offers o WHERE {where}", **params)
        return int((await session.execute(stmt, p)).scalar() or 0)
    insert = f"""
        INSERT INTO offer_price_archive (
            id, archived_on, provider, country, region, departure_month, duration_nights, meal_type,
            hotel_stars, adults, children, offers, price_min, price_median, price_avg, price_max,
            lowest_seen_median, price_changes)
        SELECT gen_random_uuid(), :today, o.provider, o.country, o.region,
               date_trunc('month', o.departure_date)::date, o.duration_nights, o.meal_type,
               round(o.hotel_stars), o.adults, o.children, count(*),
               min(o.price_per_person),
               percentile_cont(0.5) WITHIN GROUP (ORDER BY o.price_per_person),
               avg(o.price_per_person), max(o.price_per_person),
               percentile_cont(0.5) WITHIN GROUP (ORDER BY LEAST(o.price_per_person, COALESCE(h.lowest, o.price_per_person))),
               COALESCE(sum(h.changes), 0)
        FROM offers o
        LEFT JOIN LATERAL (
            SELECT min(price_per_person) AS lowest, count(*) AS changes
            FROM price_history WHERE offer_id = o.id
        ) h ON true
        WHERE {where}
        GROUP BY o.provider, o.country, o.region, date_trunc('month', o.departure_date)::date,
                 o.duration_nights, o.meal_type, round(o.hotel_stars), o.adults, o.children
    """
    stmt, p = _p(insert, today=today, **params)
    await session.execute(stmt, p)
    stmt, p = _p(f"DELETE FROM offers o WHERE {where}", **params)
    return int((await session.execute(stmt, p)).rowcount or 0)


async def trim_logs(session: AsyncSession, now: datetime, today: date, dry_run: bool) -> dict[str, int]:
    days = lambda n: now - timedelta(days=n)  # noqa: E731
    rules: dict[str, tuple[str, str, dict[str, Any]]] = {
        "alert_timeline": ("alert_timeline", "timestamp < :before", {"before": days(settings.retention_alert_timeline_days)}),
        "alert_events": ("alert_events", "triggered_at < :before", {"before": days(settings.retention_alert_events_days)}),
        "offer_events": ("offer_events", "created_at < :before", {"before": days(settings.retention_offer_events_days)}),
        "flight_notifications": (
            "flight_watch_notifications",
            "sent_at < :before",
            {"before": days(settings.retention_flight_notifications_days)},
        ),
        "saved_search_notifications": (
            "saved_search_notifications",
            "offer_id IN (SELECT id FROM offers WHERE departure_date < :today)",
            {"today": today},
        ),
        "link_prices": (
            "link_watch_prices",
            "checked_at < :before AND watch_id IN (SELECT id FROM link_watches WHERE NOT active)",
            {"before": days(settings.retention_link_prices_days)},
        ),
    }
    out: dict[str, int] = {}
    for name, (table, where, params) in rules.items():
        out[name] = await _run(
            session,
            dry_run,
            f"SELECT count(*) FROM {table} WHERE {where}",
            f"DELETE FROM {table} WHERE {where}",
            **params,
        )
    return out


# Which tables each step deletes from, for VACUUM.
_STEP_TABLES = {
    "legacy_ids": ["offers", "price_history"],
    "legacy_glitches": ["price_history"],
    "history_dupes": ["price_history"],
    "archived": ["offers", "price_history"],
    "alert_timeline": ["alert_timeline"],
    "alert_events": ["alert_events"],
    "offer_events": ["offer_events"],
    "flight_notifications": ["flight_watch_notifications"],
    "saved_search_notifications": ["saved_search_notifications"],
    "link_prices": ["link_watch_prices"],
}


async def run_retention(session: AsyncSession, *, dry_run: bool = False, now: datetime | None = None) -> RetentionReport:
    """Run every step in one transaction (all or nothing). The caller's session is committed."""
    now = now or datetime.now(UTC)
    today = now.date()
    report = RetentionReport(dry_run=dry_run, started_at=now)
    purchased = await _purchased_ids(session)
    c = report.counts
    c["departed"] = await mark_departed(session, today, now, dry_run)
    c["legacy_ids"] = await delete_legacy_ids(session, purchased, dry_run)
    c["legacy_glitches"] = await delete_legacy_glitches(session, dry_run)
    c["history_dupes"] = await delete_history_dupes(session, dry_run)
    c["slimmed"] = await slim_gone_offers(session, purchased, now, dry_run)
    c["archived"] = await archive_old_offers(session, purchased, today, dry_run)
    c.update(await trim_logs(session, now, today, dry_run))
    report.finished_at = datetime.now(UTC)
    if not dry_run:  # a dry run only ran SELECTs
        from app.trips.store import save_json

        await save_json(session, LAST_RUN_KEY, report.to_json())
        await session.commit()
    logger.info("Retention%s: %s", " (dry run)" if dry_run else "", c)
    return report


async def vacuum_after(report: RetentionReport) -> list[str]:
    """VACUUM ANALYZE tables that lost many rows, so the space is reused (not FULL: no lock)."""
    if report.dry_run:
        return []
    tables: set[str] = set()
    for step, n in report.counts.items():
        if n >= VACUUM_MIN_ROWS:
            tables.update(_STEP_TABLES.get(step, []))
    if not tables:
        return []
    from app.database.session import engine

    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        for t in sorted(tables):
            await conn.execute(text(f"VACUUM (ANALYZE) {t}"))
    report.vacuumed = sorted(tables)
    return report.vacuumed


async def storage_report(session: AsyncSession) -> dict[str, Any]:
    """Database size, biggest tables and what the offers table holds, for Ustawienia → Dane."""
    from app.trips.store import load_json

    db_bytes = (await session.execute(text("SELECT pg_database_size(current_database())"))).scalar() or 0
    rows = (
        await session.execute(
            text(
                """SELECT c.relname, pg_total_relation_size(c.oid) AS bytes,
                          GREATEST(c.reltuples, 0)::bigint AS approx_rows
                   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE c.relkind = 'r' AND n.nspname = 'public'
                   ORDER BY bytes DESC LIMIT 12"""
            )
        )
    ).all()
    status_rows = (
        await session.execute(
            text("SELECT availability_status, count(*) FROM offers GROUP BY availability_status")
        )
    ).all()
    rules = " OR ".join(
        f"(provider = '{prov}' AND external_id NOT LIKE '{pattern}')" for prov, pattern in LEGACY_ID_RULES.items()
    )
    legacy = (await session.execute(text(f"SELECT count(*) FROM offers WHERE {rules}"))).scalar() or 0
    history = (await session.execute(text("SELECT count(*) FROM price_history"))).scalar() or 0
    archive = (await session.execute(text("SELECT count(*), COALESCE(sum(offers), 0) FROM offer_price_archive"))).one()
    return {
        "database_bytes": int(db_bytes),
        "tables": [{"name": r[0], "bytes": int(r[1]), "approx_rows": int(r[2])} for r in rows],
        "offers_by_status": {r[0]: int(r[1]) for r in status_rows},
        "legacy_offers": int(legacy),
        "price_history_rows": int(history),
        "archive_rows": int(archive[0]),
        "archived_offers": int(archive[1]),
        "last_run": await load_json(session, LAST_RUN_KEY),
        "policy": {
            "enabled": settings.retention_enabled,
            "slim_after_days": settings.retention_slim_after_days,
            "offer_keep_days": settings.retention_offer_keep_days,
            "alert_timeline_days": settings.retention_alert_timeline_days,
            "alert_events_days": settings.retention_alert_events_days,
            "offer_events_days": settings.retention_offer_events_days,
            "link_prices_days": settings.retention_link_prices_days,
            "flight_history_days": settings.flights_history_days,
            "flight_notifications_days": settings.retention_flight_notifications_days,
        },
    }
