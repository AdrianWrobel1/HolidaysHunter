"""Which search profile ("dla kogo szukam") a request or job works for.

The app can search for several people at once (e.g. "Ja" and "Rodzice"), each with
their own party, airports, budget, weather, blacklist and watched hotels. Per-profile
data lives in app_settings under a scoped key:

- the main profile ("main") keeps the original keys (``user_preferences``,
  ``blacklist``, ``watched_hotels``), so existing data needs no migration;
- any other profile uses ``<key>@<profile id>``.

Web requests pick the profile from the ``hh_profile`` cookie (set by the frontend's
profile switcher, see ``ProfileMiddleware``). Background jobs (scheduler, Telegram) pass
the profile id explicitly or use ``use_profile``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

MAIN_PROFILE = "main"
PROFILE_COOKIE = "hh_profile"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")

_current: ContextVar[str] = ContextVar("search_profile", default=MAIN_PROFILE)


def valid_profile_id(value: str | None) -> bool:
    return bool(value) and bool(_ID_RE.match(value or ""))


def current_profile() -> str:
    return _current.get()


def set_current_profile(profile_id: str | None) -> None:
    _current.set(profile_id if valid_profile_id(profile_id) else MAIN_PROFILE)


@contextmanager
def use_profile(profile_id: str | None) -> Iterator[str]:
    token = _current.set(profile_id if valid_profile_id(profile_id) else MAIN_PROFILE)
    try:
        yield _current.get()
    finally:
        _current.reset(token)


def scoped_key(base: str, profile_id: str | None = None) -> str:
    """app_settings key of ``base`` for the given (default: current) profile."""
    pid = profile_id if profile_id is not None else current_profile()
    if not valid_profile_id(pid) or pid == MAIN_PROFILE:
        return base
    return f"{base}@{pid}"


class ProfileMiddleware:
    """Pure ASGI middleware: reads the ``hh_profile`` cookie into the context var.

    Pure ASGI (not BaseHTTPMiddleware) so the context var is visible in the endpoint."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        profile = None
        for name, value in scope.get("headers") or []:
            if name == b"cookie":
                profile = _cookie_value(value.decode("latin-1"), PROFILE_COOKIE) or profile
            elif name == b"x-hh-profile":
                profile = value.decode("latin-1").strip() or profile
        with use_profile(profile):
            return await self.app(scope, receive, send)


def _cookie_value(header: str, name: str) -> str | None:
    for part in header.split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v.strip() or None
    return None
