"""Single-user auth: middleware, login/logout, rate limiting, clear-all guard."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.core import auth as auth_module
from app.core.auth import (
    AuthMiddleware,
    LoginRateLimiter,
    create_session_token,
    verify_session_token,
)
from app.core.config import settings


@pytest.fixture
def auth_settings(monkeypatch):
    monkeypatch.setattr(settings, "auth_disabled", False)
    monkeypatch.setattr(settings, "app_password", "tajne-haslo")
    monkeypatch.setattr(settings, "api_token", "skrypt-token")
    monkeypatch.setattr(settings, "auth_secret", "")
    monkeypatch.setattr(settings, "auth_cookie_secure", False)
    monkeypatch.setattr(auth_module, "login_rate_limiter", LoginRateLimiter(3, 900))
    monkeypatch.setattr("app.api.auth.login_rate_limiter", auth_module.login_rate_limiter)
    return settings


@pytest.fixture
def client(auth_settings):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/offers")
    async def offers():
        return {"items": []}

    @app.delete("/api/offers/clear-all")
    async def clear_all():
        return {"status": "deleted"}

    @app.post("/api/telegram/webhook")
    async def webhook():
        return {"ok": True}

    return TestClient(app)


def test_protected_endpoint_requires_login(client):
    assert client.get("/api/offers").status_code == 401
    assert client.delete("/api/offers/clear-all").status_code == 401


def test_public_paths_stay_open(client):
    assert client.get("/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"authenticated": False, "configured": True}
    assert client.post("/api/telegram/webhook").status_code == 200


def test_login_sets_cookie_and_unlocks_api(client):
    assert client.post("/api/auth/login", json={"password": "zle"}).status_code == 401
    res = client.post("/api/auth/login", json={"password": "tajne-haslo"})
    assert res.status_code == 200
    cookie_header = res.headers["set-cookie"].lower()
    assert "httponly" in cookie_header and "samesite=lax" in cookie_header
    assert client.get("/api/offers").status_code == 200
    assert client.get("/api/auth/status").json()["authenticated"] is True

    client.post("/api/auth/logout")
    assert client.get("/api/offers").status_code == 401


def test_bearer_token_works_for_scripts(client):
    ok = client.get("/api/offers", headers={"Authorization": "Bearer skrypt-token"})
    assert ok.status_code == 200
    assert client.get("/api/offers", headers={"Authorization": "Bearer zly"}).status_code == 401


def test_login_rate_limit(client):
    for _ in range(3):
        assert client.post("/api/auth/login", json={"password": "zle"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "tajne-haslo"}).status_code == 429


def test_missing_password_fails_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "app_password", "")
    assert client.get("/api/offers").status_code == 503
    assert client.post("/api/auth/login", json={"password": ""}).status_code == 503


def test_session_token_expiry_and_tampering(auth_settings):
    token = create_session_token(now=1_000_000)
    assert verify_session_token(token, now=1_000_001)
    assert not verify_session_token(token, now=1_000_000 + 31 * 86400)
    version, expires, sig = token.split(".")
    assert not verify_session_token(f"{version}.{int(expires) + 999}.{sig}", now=1_000_001)
    assert not verify_session_token("garbage", now=1_000_001)


def test_changing_password_invalidates_sessions(auth_settings, monkeypatch):
    token = create_session_token()
    monkeypatch.setattr(settings, "app_password", "nowe-haslo")
    assert not verify_session_token(token)


def test_clear_all_requires_confirmation():
    from app.main import app

    with TestClient(app) as real_client:
        res = real_client.delete("/api/offers/clear-all")
        assert res.status_code == 400
        assert "USUN-WSZYSTKO" in res.json()["detail"]


def test_real_app_routes_are_protected(auth_settings):
    from app.main import app

    real_client = TestClient(app)
    for method, path in [
        ("get", "/api/offers"),
        ("delete", "/api/offers/clear-all"),
        ("get", "/api/profiles"),
        ("post", "/debug/qa/run"),
        ("get", "/docs"),
        ("get", "/openapi.json"),
    ]:
        assert getattr(real_client, method)(path).status_code == 401, path
