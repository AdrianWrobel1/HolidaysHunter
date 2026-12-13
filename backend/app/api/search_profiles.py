"""Search profiles API: for whom the app searches ("Ja", "Rodzice", ...).

The active profile of a browser is the ``hh_profile`` cookie (app.core.search_profile);
every preferences/blacklist/watched-hotels/saved-search endpoint then works on it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.party import party_from_preferences
from app.core.search_profile import MAIN_PROFILE, PROFILE_COOKIE, current_profile
from app.database.session import get_session
from app.models.travel_profile import TravelProfile
from app.services.app_settings_service import load_preferences
from app.services.search_profiles_service import (
    create_search_profile,
    delete_search_profile,
    load_search_profiles,
    update_search_profile,
)

router = APIRouter(prefix="/api/search-profiles", tags=["search-profiles"])


class SearchProfileOut(BaseModel):
    id: str
    name: str
    emoji: str | None = None
    telegram_chat_id: str | None = None
    is_main: bool
    is_current: bool
    party_label: str
    family_pricing: bool
    home_airports: list[str]
    saved_searches: int


class SearchProfilesOut(BaseModel):
    current: str
    profiles: list[SearchProfileOut]


class SearchProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    emoji: str | None = Field(None, max_length=8)
    telegram_chat_id: str | None = None
    copy_from: str | None = None


class SearchProfileUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    emoji: str | None = Field(None, max_length=8)
    telegram_chat_id: str | None = None


async def _listing(session: AsyncSession) -> SearchProfilesOut:
    profiles = await load_search_profiles(session)
    current = current_profile()
    if current not in {p.id for p in profiles}:
        current = MAIN_PROFILE
    counts = dict(
        (
            await session.execute(
                select(TravelProfile.search_profile_id, func.count(TravelProfile.id)).group_by(
                    TravelProfile.search_profile_id
                )
            )
        ).all()
    )
    out = []
    for p in profiles:
        prefs = await load_preferences(session, p.id)
        party = party_from_preferences(prefs)
        label = f"{prefs.adults} dorosłych" + (f" + {prefs.children} dzieci" if prefs.children else "")
        if prefs.children and prefs.child_ages:
            label += f" ({', '.join(str(a) for a in prefs.child_ages)} l.)"
        out.append(
            SearchProfileOut(
                id=p.id,
                name=p.name,
                emoji=p.emoji,
                telegram_chat_id=p.telegram_chat_id,
                is_main=p.is_main,
                is_current=p.id == current,
                party_label=label,
                family_pricing=party is not None,
                home_airports=prefs.home_airports,
                saved_searches=int(counts.get(p.id, 0)),
            )
        )
    return SearchProfilesOut(current=current, profiles=out)


@router.get("", response_model=SearchProfilesOut)
async def list_search_profiles(session: AsyncSession = Depends(get_session)):
    return await _listing(session)


@router.post("", response_model=SearchProfilesOut, status_code=201)
async def add_search_profile(
    body: SearchProfileCreate, response: Response, session: AsyncSession = Depends(get_session)
):
    try:
        created = await create_search_profile(
            session,
            body.name,
            emoji=body.emoji,
            telegram_chat_id=body.telegram_chat_id,
            copy_from=body.copy_from,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await session.commit()
    _set_cookie(response, created.id)
    from app.core.search_profile import use_profile

    with use_profile(created.id):
        return await _listing(session)


@router.patch("/{profile_id}", response_model=SearchProfilesOut)
async def edit_search_profile(
    profile_id: str, body: SearchProfileUpdate, session: AsyncSession = Depends(get_session)
):
    fields = body.model_dump(exclude_unset=True)
    try:
        updated = await update_search_profile(session, profile_id, **fields)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if updated is None:
        raise HTTPException(404, "Nie ma takiego profilu")
    await session.commit()
    return await _listing(session)


@router.delete("/{profile_id}", response_model=SearchProfilesOut)
async def remove_search_profile(
    profile_id: str, response: Response, session: AsyncSession = Depends(get_session)
):
    try:
        deleted = await delete_search_profile(session, profile_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, "Nie ma takiego profilu")
    await session.commit()
    from app.core.search_profile import use_profile

    if current_profile() == profile_id:
        _set_cookie(response, MAIN_PROFILE)
        with use_profile(MAIN_PROFILE):
            return await _listing(session)
    return await _listing(session)


@router.post("/{profile_id}/activate", response_model=SearchProfilesOut)
async def activate_search_profile(
    profile_id: str, response: Response, session: AsyncSession = Depends(get_session)
):
    """Make this the profile of this browser (cookie); the app then shows its data."""
    if profile_id not in {p.id for p in await load_search_profiles(session)}:
        raise HTTPException(404, "Nie ma takiego profilu")
    _set_cookie(response, profile_id)
    from app.core.search_profile import use_profile

    with use_profile(profile_id):
        return await _listing(session)


def _set_cookie(response: Response, profile_id: str) -> None:
    response.set_cookie(
        PROFILE_COOKIE, profile_id, max_age=400 * 24 * 3600, samesite="lax", httponly=False, path="/"
    )
