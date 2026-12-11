"""Telegram webhook receiver.

Telegram POSTs every bot update here (registered with setWebhook on startup).
The request is authenticated by the secret Telegram echoes in the
X-Telegram-Bot-Api-Secret-Token header, not by the app session, so this path
is listed in app.core.auth.PUBLIC_PATHS.
"""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from app.core.config import settings
from app.notifications.telegram_bot import telegram_bot_listener

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    # Commands are accepted only in webhook mode. A webhook left registered after
    # switching to "off" (or "polling") must not keep executing commands.
    # Muting notifications (set_enabled(False)) must not disable commands.
    if not telegram_bot_listener.has_token or settings.resolved_telegram_mode != "webhook":
        raise HTTPException(status_code=404, detail="Not found")
    if not telegram_bot_listener.is_valid_webhook_secret(x_telegram_bot_api_secret_token):
        raise HTTPException(status_code=401, detail="Invalid secret")

    try:
        update: Any = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON") from None
    if not isinstance(update, dict):
        raise HTTPException(status_code=400, detail="Invalid update")

    # Answer Telegram immediately; commands such as /skanuj can take minutes and
    # Telegram would otherwise retry the same update.
    background_tasks.add_task(telegram_bot_listener.process_webhook_update, update)
    return {"ok": True}
