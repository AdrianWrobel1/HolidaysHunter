"""Telegram webhook mode: secret check, dedup, background dispatch, setWebhook."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.telegram import router as telegram_router
from app.core.config import settings
from app.notifications.telegram_bot import TelegramBotListener, telegram_bot_listener


@pytest.fixture
def configured_bot(monkeypatch):
    monkeypatch.setattr(telegram_bot_listener, "_bot_token", "123:ABC")
    monkeypatch.setattr(telegram_bot_listener, "_allowed_chat_id", "42")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "")
    monkeypatch.setattr(settings, "telegram_mode", "webhook")
    handler = AsyncMock()
    monkeypatch.setattr(telegram_bot_listener, "_handle_update", handler)
    telegram_bot_listener._recent_update_ids.clear()
    return handler


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(telegram_router)
    return TestClient(app)


def test_webhook_rejects_missing_or_wrong_secret(client, configured_bot):
    update = {"update_id": 1, "message": {"chat": {"id": 42}, "text": "/status"}}
    assert client.post("/api/telegram/webhook", json=update).status_code == 401
    res = client.post(
        "/api/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": "zly"},
    )
    assert res.status_code == 401
    configured_bot.assert_not_called()


def test_webhook_dispatches_update_once(client, configured_bot):
    secret = telegram_bot_listener.webhook_secret()
    update = {"update_id": 7, "message": {"chat": {"id": 42}, "text": "/status"}}
    headers = {"X-Telegram-Bot-Api-Secret-Token": secret}

    assert client.post("/api/telegram/webhook", json=update, headers=headers).json() == {"ok": True}
    # Telegram retry of the same update must not run the command twice.
    assert client.post("/api/telegram/webhook", json=update, headers=headers).status_code == 200
    configured_bot.assert_awaited_once_with(update)


def test_webhook_404_when_bot_not_configured(client, monkeypatch):
    monkeypatch.setattr(telegram_bot_listener, "_bot_token", "")
    assert client.post("/api/telegram/webhook", json={}).status_code == 404


def test_explicit_secret_is_used(monkeypatch):
    monkeypatch.setattr(settings, "telegram_webhook_secret", "moj-sekret")
    bot = TelegramBotListener()
    bot._bot_token = "123:ABC"
    assert bot.is_valid_webhook_secret("moj-sekret")
    assert not bot.is_valid_webhook_secret("inny")


def test_resolved_mode(monkeypatch):
    monkeypatch.setattr(settings, "telegram_mode", "auto")
    monkeypatch.setattr(settings, "telegram_webhook_url", "")
    assert settings.resolved_telegram_mode == "off"
    monkeypatch.setattr(settings, "telegram_webhook_url", "https://x.example/api/telegram/webhook")
    assert settings.resolved_telegram_mode == "webhook"
    monkeypatch.setattr(settings, "telegram_mode", "polling")
    assert settings.resolved_telegram_mode == "polling"


async def test_start_in_webhook_mode_registers_webhook_and_never_polls(monkeypatch):
    calls: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = request.read()
        calls.append((method, json.loads(body) if body else {}))
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "username": "hh_bot"}})
        return httpx.Response(200, json={"ok": True, "result": True})

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.notifications.telegram_bot.httpx.AsyncClient",
        lambda **kw: real_client(transport=transport, **kw),
    )
    monkeypatch.setattr(settings, "telegram_mode", "auto")
    monkeypatch.setattr(settings, "telegram_webhook_url", "https://x.example/api/telegram/webhook")

    bot = TelegramBotListener()
    bot._bot_token = "123:ABC"
    await bot.start()
    try:
        methods = [m for m, _ in calls]
        assert methods == ["getMe", "setWebhook"]
        payload = calls[1][1]
        assert payload["url"] == "https://x.example/api/telegram/webhook"
        assert payload["secret_token"] == bot.webhook_secret()
        assert bot._task is None  # no polling loop
        assert "deleteWebhook" not in methods
    finally:
        await bot.stop()


async def test_start_off_mode_does_nothing(monkeypatch):
    monkeypatch.setattr(settings, "telegram_mode", "off")
    bot = TelegramBotListener()
    bot._bot_token = "123:ABC"
    await bot.start()
    assert bot._client is None and bot._task is None


def test_webhook_rejected_when_mode_is_not_webhook(client, configured_bot, monkeypatch):
    for mode in ("off", "polling"):
        monkeypatch.setattr(settings, "telegram_mode", mode)
        headers = {"X-Telegram-Bot-Api-Secret-Token": telegram_bot_listener.webhook_secret()}
        r = client.post("/api/telegram/webhook", json={"update_id": 1}, headers=headers)
        assert r.status_code == 404
    configured_bot.assert_not_called()


def test_muting_notifications_keeps_webhook_commands(client, configured_bot, monkeypatch):
    monkeypatch.setattr(type(telegram_bot_listener), "_enabled", False)
    headers = {"X-Telegram-Bot-Api-Secret-Token": telegram_bot_listener.webhook_secret()}
    r = client.post("/api/telegram/webhook", json={"update_id": 77}, headers=headers)
    assert r.status_code == 200
