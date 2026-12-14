"""Single-user authentication.

HolidaysHunter has exactly one user, so there are no accounts: one password
(APP_PASSWORD) unlocks the app and yields a signed, HttpOnly session cookie.
Scripts can use a static Bearer token (API_TOKEN) instead.

Everything is enforced by ``AuthMiddleware``, which is fail-closed: every path
is protected unless it is explicitly listed in ``PUBLIC_PATHS``.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections import defaultdict, deque

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings

logger = logging.getLogger(__name__)

# Paths reachable without a session. Everything else requires auth.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/api/health",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/status",
        # Protected by its own secret header (see app/api/telegram.py).
        "/api/telegram/webhook",
    }
)

# Path prefixes reachable without a session. Only guest links whose secret is in the URL
# (shared planning: /api/public/together/<token>); every handler there checks the token.
PUBLIC_PREFIXES: tuple[str, ...] = ("/api/public/together/",)

# Brute-force protection for /api/auth/login.
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 15 * 60


def _secret() -> bytes:
    if settings.auth_secret:
        return settings.auth_secret.encode()
    return hashlib.sha256(f"holidayshunter-session:{settings.app_password}".encode()).digest()


def _sign(payload: str) -> str:
    # The password is always part of the signed data, so changing APP_PASSWORD
    # revokes every session even when AUTH_SECRET is set explicitly.
    password_tag = hashlib.sha256(settings.app_password.encode()).hexdigest()
    message = f"{payload}|{password_tag}".encode()
    return hmac.new(_secret(), message, hashlib.sha256).hexdigest()


def create_session_token(now: float | None = None) -> str:
    expires = int((now or time.time()) + settings.auth_session_days * 86400)
    payload = f"v1.{expires}"
    return f"{payload}.{_sign(payload)}"


def verify_session_token(token: str | None, now: float | None = None) -> bool:
    if not token or not settings.app_password:
        return False
    try:
        version, expires_str, signature = token.split(".")
        expires = int(expires_str)
    except ValueError:
        return False
    if version != "v1":
        return False
    if not hmac.compare_digest(signature, _sign(f"{version}.{expires_str}")):
        return False
    return expires > (now or time.time())


def check_password(candidate: str) -> bool:
    if not settings.app_password:
        return False
    return hmac.compare_digest(candidate.encode(), settings.app_password.encode())


def _check_bearer(header: str | None) -> bool:
    if not settings.api_token or not header:
        return False
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    return hmac.compare_digest(token.strip().encode(), settings.api_token.encode())


def is_request_authenticated(request: Request) -> bool:
    if settings.auth_disabled:
        return True
    if _check_bearer(request.headers.get("authorization")):
        return True
    return verify_session_token(request.cookies.get(settings.auth_cookie_name))


def auth_configured() -> bool:
    return settings.auth_disabled or bool(settings.app_password)


class LoginRateLimiter:
    """In-memory sliding window of failed logins per client key."""

    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        attempts = self._failures[key]
        while attempts and attempts[0] <= now - self.window_seconds:
            attempts.popleft()
        return attempts

    def is_blocked(self, key: str, now: float | None = None) -> bool:
        return len(self._prune(key, now or time.time())) >= self.max_failures

    def record_failure(self, key: str, now: float | None = None) -> None:
        now = now or time.time()
        self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


login_rate_limiter = LoginRateLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS)


def client_key(request: Request) -> str:
    """Client address for rate limiting.

    X-Forwarded-For is caller-controlled, so it is used only when
    TRUSTED_PROXY_HOPS says how many trusted proxies append to it; the entry
    added by the outermost trusted proxy is taken (counted from the right).
    """
    hops = settings.trusted_proxy_hops
    if hops > 0:
        forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        forwarded = [p for p in forwarded if p]
        if len(forwarded) >= hops:
            return forwarded[-hops]
    return request.client.host if request.client else "unknown"


def _public_prefix(path: str) -> bool:
    # ".." could walk out of the public area if anything in front normalised it later
    return path.startswith(PUBLIC_PREFIXES) and ".." not in path


class AuthMiddleware:
    """Reject every non-public request that lacks a valid session or token."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        path = request.url.path.rstrip("/") or "/"

        if request.method == "OPTIONS" or path in PUBLIC_PATHS or _public_prefix(path):
            await self.app(scope, receive, send)
            return

        if not auth_configured():
            response = JSONResponse(
                status_code=503,
                content={"detail": "Brak konfiguracji logowania: ustaw APP_PASSWORD."},
            )
            await response(scope, receive, send)
            return

        if not is_request_authenticated(request):
            response = JSONResponse(status_code=401, content={"detail": "Wymagane logowanie."})
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def log_auth_configuration() -> None:
    if settings.auth_disabled:
        logger.warning("AUTH_DISABLED=true — the API is open to anyone. Use only locally.")
    elif not settings.app_password:
        logger.error("APP_PASSWORD is not set — every API endpoint will answer 503.")
