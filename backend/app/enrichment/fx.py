"""EUR/USD -> PLN mid rates from the NBP public API (table A), cached for a day in app_settings."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enrichment import AppSetting

logger = logging.getLogger(__name__)

NBP_URL = "https://api.nbp.pl/api/exchangerates/rates/a/{code}/?format=json"
FX_KEY = "fx_rates"
MAX_AGE = timedelta(hours=24)


async def get_rates(
    session: AsyncSession,
    fallback: dict[str, float],
    client: httpx.AsyncClient | None = None,
) -> dict:
    """{"EUR": 4.2, "USD": 3.6, "source": "NBP 2026-12-10" | "ustawienia"}."""
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == FX_KEY))
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    if row and now - datetime.fromisoformat(row.value["fetched_at"]) < MAX_AGE:
        return row.value["rates"]

    own_client = client is None
    client = client or httpx.AsyncClient(timeout=10)
    rates: dict = {}
    effective = None
    try:
        for code in ("EUR", "USD"):
            resp = await client.get(NBP_URL.format(code=code.lower()))
            resp.raise_for_status()
            entry = resp.json()["rates"][0]
            rates[code] = float(entry["mid"])
            effective = entry.get("effectiveDate")
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        logger.warning("NBP rates unavailable: %s", exc)
        rates = {}
    finally:
        if own_client:
            await client.aclose()

    if len(rates) == 2:
        rates["source"] = f"NBP {effective}"
        value = {"rates": rates, "fetched_at": now.isoformat()}
        if row:
            row.value = value
        else:
            session.add(AppSetting(key=FX_KEY, value=value))
        await session.flush()
        return rates
    if row:  # stale NBP rates beat the configured fallback
        return row.value["rates"]
    return {**fallback, "source": "ustawienia (NBP niedostępny)"}
