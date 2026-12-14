"""Agencies switched off in the control panel: the scheduler skips their imports.

Already imported offers stay visible; only new imports stop. Useful when an agency
blocks bots or changes its page, and later for the commercial version (only agencies
that allow affiliate links).
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.activity import DISABLED_PROVIDERS_KEY
from app.enrichment.store import upsert
from app.models.enrichment import AppSetting
from app.models.enums import Provider

logger = logging.getLogger(__name__)


async def load_disabled_providers(session: AsyncSession) -> set[str]:
    row = (
        await session.execute(select(AppSetting.value).where(AppSetting.key == DISABLED_PROVIDERS_KEY))
    ).scalar_one_or_none()
    values = (row or {}).get("providers", []) if isinstance(row, dict) else []
    valid = {p.value for p in Provider}
    return {v for v in values if v in valid}


async def set_provider_enabled(session: AsyncSession, provider: Provider, enabled: bool) -> set[str]:
    disabled = await load_disabled_providers(session)
    if enabled:
        disabled.discard(provider.value)
    else:
        disabled.add(provider.value)
    await upsert(session, AppSetting, "key", {"key": DISABLED_PROVIDERS_KEY, "value": {"providers": sorted(disabled)}})
    return disabled


async def disabled_providers() -> set[str]:
    """For the scheduler: own session, never raises (nothing disabled on error)."""
    from app.database.session import async_session_factory

    try:
        async with async_session_factory() as session:
            return await load_disabled_providers(session)
    except Exception:
        logger.exception("Panel: could not read disabled providers")
        return set()
