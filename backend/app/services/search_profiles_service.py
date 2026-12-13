"""Search profiles: for whom the app searches ("Ja", "Rodzice", "Kasia z dziećmi"...).

Each profile has its own preferences (party, airports, budget, weather...), blacklist and
watched hotels (see app.core.search_profile for the storage keys), its own saved searches
(travel_profiles.search_profile_id) and optionally its own Telegram chat. The list itself
is one app_settings row. The main profile always exists and cannot be deleted.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from datetime import date

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.party import Party, party_from_preferences
from app.core.search_profile import MAIN_PROFILE, scoped_key, valid_profile_id
from app.enrichment.store import upsert
from app.models.enrichment import AppSetting

PROFILES_KEY = "search_profiles"
MAX_PROFILES = 12
# Keys stored per profile; deleted together with the profile.
SCOPED_KEYS = ("user_preferences", "blacklist", "watched_hotels")


class SearchProfile(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    emoji: str | None = Field(None, max_length=8)
    # Telegram chat for this profile's alerts; empty = the main chat (TELEGRAM_CHAT_ID),
    # with the profile's name in the message.
    telegram_chat_id: str | None = Field(None, max_length=40)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Nazwa nie może być pusta")
        return v

    @field_validator("telegram_chat_id")
    @classmethod
    def _chat(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        if not re.fullmatch(r"-?\d{1,20}|@[A-Za-z0-9_]{4,40}", v):
            raise ValueError("Chat ID Telegrama to liczba (np. 123456789) albo @nazwa_kanału")
        return v

    @property
    def is_main(self) -> bool:
        return self.id == MAIN_PROFILE


class SearchProfiles(BaseModel):
    profiles: list[SearchProfile] = Field(default_factory=list)


def _main_default() -> SearchProfile:
    return SearchProfile(id=MAIN_PROFILE, name="Ja")


async def load_search_profiles(session: AsyncSession) -> list[SearchProfile]:
    """All profiles, the main one first (created on the fly when nothing is saved)."""
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == PROFILES_KEY))
    ).scalar_one_or_none()
    data = SearchProfiles.model_validate(row.value) if row and row.value else SearchProfiles()
    profiles = [p for p in data.profiles if valid_profile_id(p.id)]
    if not any(p.is_main for p in profiles):
        profiles.insert(0, _main_default())
    profiles.sort(key=lambda p: (not p.is_main))
    return profiles


async def _save(session: AsyncSession, profiles: list[SearchProfile]) -> None:
    await upsert(
        session,
        AppSetting,
        "key",
        {"key": PROFILES_KEY, "value": SearchProfiles(profiles=profiles).model_dump(mode="json")},
    )


async def get_search_profile(session: AsyncSession, profile_id: str) -> SearchProfile | None:
    return next((p for p in await load_search_profiles(session) if p.id == profile_id), None)


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name.replace("ł", "l").replace("Ł", "L"))
    ascii_name = ascii_name.encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:24]
    return slug or "profil"


async def create_search_profile(
    session: AsyncSession,
    name: str,
    emoji: str | None = None,
    telegram_chat_id: str | None = None,
    copy_from: str | None = None,
) -> SearchProfile:
    from app.services.app_settings_service import load_preferences, save_preferences

    profiles = await load_search_profiles(session)
    if len(profiles) >= MAX_PROFILES:
        raise ValueError(f"Można mieć najwyżej {MAX_PROFILES} profili")
    taken = {p.id for p in profiles}
    base = _slug(name)
    pid = base if base not in taken and base != MAIN_PROFILE else f"{base}-{secrets.token_hex(2)}"
    profile = SearchProfile(id=pid, name=name, emoji=emoji, telegram_chat_id=telegram_chat_id)
    profiles.append(profile)
    await _save(session, profiles)
    # A new profile starts from a copy of another one's answers (default: the main one),
    # minus who travels: the point of a second profile is usually a different party.
    source = copy_from if copy_from and copy_from in taken else MAIN_PROFILE
    prefs = await load_preferences(session, source)
    prefs = prefs.model_copy(
        update={
            "display_name": name,
            "tutorial_done": True,
            "onboarded": prefs.onboarded,
        }
    )
    await save_preferences(session, prefs, pid)
    return profile


async def update_search_profile(session: AsyncSession, profile_id: str, **fields) -> SearchProfile | None:
    profiles = await load_search_profiles(session)
    for i, p in enumerate(profiles):
        if p.id == profile_id:
            updated = SearchProfile.model_validate({**p.model_dump(), **fields, "id": p.id})
            profiles[i] = updated
            await _save(session, profiles)
            return updated
    return None


async def delete_search_profile(session: AsyncSession, profile_id: str) -> bool:
    """Delete a profile, its scoped settings and its saved searches. Main cannot be deleted."""
    from app.models.travel_profile import TravelProfile

    if profile_id == MAIN_PROFILE:
        raise ValueError("Głównego profilu nie można usunąć")
    profiles = await load_search_profiles(session)
    kept = [p for p in profiles if p.id != profile_id]
    if len(kept) == len(profiles):
        return False
    await _save(session, kept)
    keys = [scoped_key(k, profile_id) for k in SCOPED_KEYS]
    await session.execute(delete(AppSetting).where(AppSetting.key.in_(keys)))
    await session.execute(delete(TravelProfile).where(TravelProfile.search_profile_id == profile_id))
    return True


async def profile_parties(session: AsyncSession, today: date | None = None) -> dict[str, Party]:
    """Party to import family prices for, per profile (only parties other than 2 adults,
    with family pricing switched on). Several profiles may share one party."""
    from app.services.app_settings_service import load_preferences

    out: dict[str, Party] = {}
    for p in await load_search_profiles(session):
        party = party_from_preferences(await load_preferences(session, p.id), today)
        if party is not None:
            out[p.id] = party
    return out


def distinct_parties(parties: dict[str, Party]) -> list[Party]:
    seen: list[Party] = []
    for party in parties.values():
        if party not in seen:
            seen.append(party)
    return seen
