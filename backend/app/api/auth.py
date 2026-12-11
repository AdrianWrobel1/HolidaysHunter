from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.core.auth import (
    auth_configured,
    check_password,
    client_key,
    create_session_token,
    is_request_authenticated,
    login_rate_limiter,
)
from app.core.config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response) -> dict:
    if settings.auth_disabled:
        return {"authenticated": True}
    if not settings.app_password:
        raise HTTPException(
            status_code=503, detail="Brak konfiguracji logowania: ustaw APP_PASSWORD."
        )

    key = client_key(request)
    if login_rate_limiter.is_blocked(key):
        raise HTTPException(status_code=429, detail="Za dużo nieudanych prób. Spróbuj za 15 minut.")

    if not check_password(body.password):
        login_rate_limiter.record_failure(key)
        raise HTTPException(status_code=401, detail="Nieprawidłowe hasło.")

    login_rate_limiter.reset(key)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=create_session_token(),
        max_age=settings.auth_session_days * 86400,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"authenticated": True}


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
    )
    return {"authenticated": False}


@router.get("/status")
async def status(request: Request) -> dict:
    return {
        "authenticated": is_request_authenticated(request),
        "configured": auth_configured(),
    }
