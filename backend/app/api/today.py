"""The "Dziś" screen: what changed since the last visit."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.services.today_service import build_today

router = APIRouter(prefix="/api/today", tags=["today"])


@router.get("")
async def today(mark_seen: bool = True, session: AsyncSession = Depends(get_session)):
    """Changes since the previous visit. ``mark_seen=false`` reads without starting a new visit."""
    return await build_today(session, mark_seen=mark_seen)
