"""Flights API: "anywhere" search, price calendar, deals, route history, alerts."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database.session import async_session_factory, get_session
from app.flights import service
from app.flights.alerts import preview_watch
from app.flights.client import FlightsApiError, FlightsNotConfigured
from app.flights.places import POLISH_AIRPORTS, ensure_places, place, search_places
from app.models.flight import FlightWatch

router = APIRouter(prefix="/api/flights", tags=["flights"])
_background: set[asyncio.Task] = set()

NOT_CONFIGURED = (
    "Loty są wyłączone: brak klucza Travelpayouts. Dodaj TRAVELPAYOUTS_TOKEN do backend/.env "
    "i uruchom ponownie backend."
)


def _codes(raw: str | None) -> list[str]:
    return [c.strip().upper() for c in (raw or "").split(",") if c.strip()]


def _require_enabled() -> None:
    if not settings.flights_enabled:
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED)


async def _run(coro):
    try:
        return await coro
    except FlightsNotConfigured as exc:
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED) from exc
    except FlightsApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/status")
async def flights_status(db: AsyncSession = Depends(get_session)):
    return await service.status(db)


@router.get("/airports")
async def airports():
    return [{"code": p.code, "name": p.name} for p in POLISH_AIRPORTS]


@router.get("/places")
async def places(q: str = Query(..., min_length=1, max_length=50)):
    await ensure_places()
    return [
        {"code": p.code, "name": p.name, "country": p.country, "country_code": p.country_code}
        for p in search_places(q)
    ]


@router.get("/anywhere")
async def anywhere(
    origins: str = Query("WAW", description="Kody IATA, po przecinku"),
    date_from: date | None = None,
    date_to: date | None = None,
    one_way: bool = False,
    min_days: int | None = Query(None, ge=1, le=60),
    max_days: int | None = Query(None, ge=1, le=60),
    direct: bool = False,
    max_price: float | None = Query(None, gt=0),
    avoid_night: bool = False,
    countries: str | None = Query(None, description="Kody krajów ISO, po przecinku"),
    sort: str = Query("price", pattern="^(price|deal)$"),
    limit: int = Query(60, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
):
    _require_enabled()
    today = datetime.now(UTC).date()
    start = max(date_from or today + timedelta(days=1), today)
    end = date_to or start + timedelta(days=60)
    if end < start:
        raise HTTPException(status_code=422, detail="Data „do” jest wcześniejsza niż „od”.")
    if (end - start).days > 120:
        raise HTTPException(status_code=422, detail="Zakres dat może mieć najwyżej 4 miesiące.")
    origin_list = _codes(origins)[:6] or ["WAW"]
    return await _run(
        service.search_anywhere(
            db,
            origin_list,
            start,
            end,
            one_way=one_way,
            min_days=min_days,
            max_days=max_days,
            direct=direct,
            max_price=max_price,
            avoid_night=avoid_night,
            countries=set(_codes(countries)) or None,
            sort=sort,
            limit=limit,
        )
    )


@router.get("/calendar")
async def calendar(
    origin: str = Query(..., min_length=3, max_length=3),
    destination: str = Query(..., min_length=3, max_length=3),
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    one_way: bool = True,
    min_days: int | None = Query(None, ge=1, le=60),
    max_days: int | None = Query(None, ge=1, le=60),
    direct: bool = False,
    db: AsyncSession = Depends(get_session),
):
    _require_enabled()
    return await _run(
        service.price_calendar(
            db,
            origin.upper(),
            destination.upper(),
            month,
            one_way=one_way,
            min_days=min_days,
            max_days=max_days,
            direct=direct,
        )
    )


@router.get("/deals")
async def deals(
    origins: str | None = None,
    min_score: int = Query(62, ge=0, le=100),
    one_way: bool | None = None,
    countries: str | None = None,
    max_price: float | None = Query(None, gt=0),
    direct: bool = False,
    avoid_night: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    max_age_hours: int = Query(48, ge=1, le=168),
    limit: int = Query(40, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
):
    return await service.top_deals(
        db,
        _codes(origins) or None,
        max_age_hours=max_age_hours,
        min_score=min_score,
        one_way=one_way,
        countries=set(_codes(countries)) or None,
        max_price=max_price,
        direct=direct,
        avoid_night=avoid_night,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )


@router.get("/route")
async def route(
    origin: str = Query(..., min_length=3, max_length=3),
    destination: str = Query(..., min_length=3, max_length=3),
    one_way: bool = True,
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    db: AsyncSession = Depends(get_session),
):
    return await service.route_history(
        db, origin.upper(), destination.upper(), one_way=one_way, depart_month=month
    )


@router.post("/refresh")
async def refresh():
    _require_enabled()
    if service._collect_lock.locked():
        return {"started": False, "message": "Pobieranie lotów już trwa."}
    task = asyncio.create_task(service.collect(async_session_factory))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"started": True, "message": "Pobieram ceny lotów. Wyniki pojawią się za 1–2 minuty."}


# --- Alerts (watches) ------------------------------------------------------------


class WatchIn(BaseModel):
    name: str = Field("", max_length=120)
    origins: list[str] = Field(..., min_length=1, max_length=10)
    destinations: list[str] = Field(default_factory=list, max_length=30)
    date_from: date | None = None
    date_to: date | None = None
    one_way: bool = False
    min_days: int | None = Field(None, ge=1, le=60)
    max_days: int | None = Field(None, ge=1, le=60)
    max_price: Decimal | None = Field(None, gt=0, le=100000)
    min_discount_pct: int | None = Field(None, ge=1, le=90)
    direct_only: bool = False
    avoid_night: bool = False
    is_active: bool = True

    @field_validator("origins", "destinations")
    @classmethod
    def _codes(cls, v: list[str]) -> list[str]:
        out = []
        for c in v:
            c = c.strip().upper()
            if len(c) != 3 or not c.isalpha():
                raise ValueError(f"Nieprawidłowy kod lotniska: {c}")
            if c not in out:
                out.append(c)
        return out

    @model_validator(mode="after")
    def _check(self):
        if self.max_price is None and self.min_discount_pct is None:
            raise ValueError(
                "Ustaw cenę maksymalną albo minimalny rabat, inaczej alert byłby za każdym lotem."
            )
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("Data „do” jest wcześniejsza niż „od”.")
        if self.min_days and self.max_days and self.max_days < self.min_days:
            raise ValueError("Maksymalna liczba dni jest mniejsza niż minimalna.")
        return self


def _default_name(w: WatchIn) -> str:
    frm = "/".join(place(o).name.split(" (")[0] for o in w.origins[:3])
    to = ", ".join(place(d).name for d in w.destinations[:3]) or "dokądkolwiek"
    return f"{frm} → {to}"[:120]


def _watch_out(w: FlightWatch) -> dict:
    return {
        "id": str(w.id),
        "name": w.name,
        "origins": w.origins,
        "origin_names": [place(o).name for o in w.origins],
        "destinations": w.destinations,
        "destination_names": [place(d).name for d in w.destinations],
        "date_from": w.date_from.isoformat() if w.date_from else None,
        "date_to": w.date_to.isoformat() if w.date_to else None,
        "one_way": w.one_way,
        "min_days": w.min_days,
        "max_days": w.max_days,
        "max_price": float(w.max_price) if w.max_price is not None else None,
        "min_discount_pct": w.min_discount_pct,
        "direct_only": w.direct_only,
        "avoid_night": w.avoid_night,
        "is_active": w.is_active,
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }


@router.get("/watches")
async def list_watches(db: AsyncSession = Depends(get_session)):
    rows = (
        (await db.execute(select(FlightWatch).order_by(FlightWatch.created_at.desc())))
        .scalars()
        .all()
    )
    return [_watch_out(w) for w in rows]


@router.post("/watches", status_code=201)
async def create_watch(body: WatchIn, db: AsyncSession = Depends(get_session)):
    data = body.model_dump()
    data["name"] = body.name.strip() or _default_name(body)
    w = FlightWatch(**data)
    db.add(w)
    await db.commit()
    await db.refresh(w)
    return _watch_out(w)


async def _get_watch(db: AsyncSession, watch_id: uuid.UUID) -> FlightWatch:
    w = await db.get(FlightWatch, watch_id)
    if w is None:
        raise HTTPException(status_code=404, detail="Nie ma takiego alertu.")
    return w


@router.put("/watches/{watch_id}")
async def update_watch(watch_id: uuid.UUID, body: WatchIn, db: AsyncSession = Depends(get_session)):
    w = await _get_watch(db, watch_id)
    data = body.model_dump()
    data["name"] = body.name.strip() or _default_name(body)
    for k, v in data.items():
        setattr(w, k, v)
    await db.commit()
    await db.refresh(w)
    return _watch_out(w)


@router.delete("/watches/{watch_id}", status_code=204)
async def delete_watch(watch_id: uuid.UUID, db: AsyncSession = Depends(get_session)):
    w = await _get_watch(db, watch_id)
    await db.delete(w)
    await db.commit()


@router.get("/watches/{watch_id}/preview")
async def watch_preview(watch_id: uuid.UUID, db: AsyncSession = Depends(get_session)):
    w = await _get_watch(db, watch_id)
    return await preview_watch(db, w)
