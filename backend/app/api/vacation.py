"""Vacation-days optimizer ("Urlop"): best periods off work and offers ranked by how much
rest they give for the leave days they cost."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.core.airports import expand_airports
from app.database.session import get_session
from app.deals.alerts import package_key
from app.models.offer import Offer
from app.services.app_settings_service import VacationPrefs, load_preferences, save_preferences
from app.services.personal_service import load_blacklist
from app.vacation.days_off import VOIVODESHIPS, WorkSchedule, describe, ferie_known, public_holidays
from app.vacation.optimizer import SORTS, TripOptions, best_windows, trip_fit

router = APIRouter(prefix="/api/vacation", tags=["vacation"])

MAX_ROWS = 20_000


class VacationQuery(VacationPrefs):
    date_from: date | None = None
    date_to: date | None = None
    nights_min: int = Field(5, ge=1, le=30)
    nights_max: int = Field(14, ge=1, le=30)
    countries: list[str] = Field(default_factory=list)
    departure_cities: list[str] = Field(default_factory=list)
    meal_types: list[str] = Field(default_factory=list)
    adults: int | None = Field(None, ge=1, le=9)
    children: int | None = Field(None, ge=0, le=9)
    price_max_pp: Decimal | None = Field(None, ge=0)
    stars_min: float | None = Field(None, ge=0, le=5)
    sort: str = Field("ratio", pattern="^(ratio|rest|price|leave)$")
    window_sort: str = Field("ratio", pattern="^(ratio|length)$")
    limit: int = Field(40, ge=1, le=200)
    # only offers inside this period off (a picked window); counts above still cover everything
    window_start: date | None = None
    window_end: date | None = None
    save: bool = Field(False, description="Zapisz grafik i województwo w profilu")


class WindowOut(BaseModel):
    start: date
    end: date
    days_off: int
    leave_days: int
    ratio: float
    holidays: list[str]
    offers_count: int
    cheapest_pp: Decimal | None
    cheapest_offer_id: str | None


class FitOffer(BaseModel):
    offer: OfferResponse
    fit: dict


class PlanResponse(BaseModel):
    windows: list[WindowOut]
    offers: list[FitOffer]
    offers_considered: int
    offers_fitting: int
    truncated: bool
    date_from: date
    date_to: date
    notes: list[str]


def schedule_of(q: VacationPrefs) -> WorkSchedule:
    return WorkSchedule(
        workdays=frozenset(q.workdays),
        extra_days_off=frozenset(q.extra_days_off),
        holidays_off=q.holidays_off,
    )


@router.get("/calendar")
async def days_off_calendar(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2024, le=2035),
    voivodeship: str | None = None,
):
    """Public holidays and school breaks of a year (for the calendar strip in the app)."""
    sched = WorkSchedule()
    days = []
    d = date(year, 1, 1)
    while d.year == year:
        info = describe(d, sched, voivodeship)
        if (info.reason and info.reason not in ("weekend",)) or info.school:
            days.append({"date": d, "holiday": info.reason if info.reason != "weekend" else None, "school": info.school})
        d += timedelta(days=1)
    return {
        "year": year,
        "holidays": [{"date": k, "name": v} for k, v in sorted(public_holidays(year).items())],
        "days": days,
        "voivodeships": list(VOIVODESHIPS),
        "ferie_known": ferie_known(year),
    }


@router.post("/plan", response_model=PlanResponse)
async def plan(q: VacationQuery, session: AsyncSession = Depends(get_session)):
    today = datetime.now(UTC).date()
    date_from = max(q.date_from or today, today)
    date_to = q.date_to or date_from + timedelta(days=365)
    nights_min, nights_max = sorted((q.nights_min, q.nights_max))
    sched = schedule_of(q)
    opts = TripOptions(
        buffer_after_return=q.buffer_after_return, work_end=q.work_end,
        school_only=q.school_only, voivodeship=q.voivodeship,
    )
    notes: list[str] = []

    if q.save:
        prefs = await load_preferences(session)
        prefs.vacation = VacationPrefs.model_validate(q.model_dump(include=set(VacationPrefs.model_fields)))
        await save_preferences(session, prefs)
        await session.commit()

    if q.school_only and not q.voivodeship:
        notes.append("Wybierz województwo, żeby uwzględnić ferie zimowe.")
    if q.school_only and q.voivodeship:
        missing = [y for y in range(date_from.year, date_to.year + 1) if not ferie_known(y)]
        if missing:
            notes.append(f"Brak oficjalnych dat ferii na {', '.join(map(str, missing))} r.: te ferie pomijamy.")

    windows = best_windows(
        sched, q.leave_days, date_from, date_to,
        min_days=nights_min + 1, max_days=max(nights_max + 1 + 4, nights_min + 1),
        school_only=q.school_only, voivodeship=q.voivodeship, top=12, sort=q.window_sort,
    )

    stmt = select(Offer).where(
        Offer.is_available.is_(True),
        Offer.departure_date >= date_from,
        Offer.return_date <= date_to,
        Offer.duration_nights >= nights_min,
        Offer.duration_nights <= nights_max,
    )
    if q.countries:
        stmt = stmt.where(Offer.country.in_(q.countries))
    if q.departure_cities:
        raw = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        stmt = stmt.where(Offer.departure_city.in_(expand_airports(q.departure_cities, raw) or q.departure_cities))
    if q.meal_types:
        stmt = stmt.where(Offer.meal_type.in_(q.meal_types))
    if q.adults is not None:
        stmt = stmt.where(Offer.adults == q.adults)
    if q.children is not None:
        stmt = stmt.where(Offer.children == q.children)
    if q.price_max_pp is not None:
        stmt = stmt.where(Offer.price_per_person <= q.price_max_pp)
    if q.stars_min:
        stmt = stmt.where(Offer.hotel_stars >= q.stars_min)
    stmt = stmt.where(*(await load_blacklist(session)).conditions())
    rows = (await session.execute(stmt.order_by(Offer.price_per_person).limit(MAX_ROWS + 1))).scalars().all()
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]

    fitting: list[tuple[Offer, dict]] = []
    for o in rows:
        fit = trip_fit(o, sched, opts)
        if fit["leave_days"] > q.leave_days:
            continue
        if q.school_only and not fit["school_ok"]:
            continue
        fitting.append((o, fit))

    # windows: how many fitting offers fall fully inside, and the cheapest one
    win_out: list[WindowOut] = []
    for w in windows:
        inside = [
            o for o, f in fitting
            if o.departure_date >= w.start
            and (o.return_date + timedelta(days=1 if q.buffer_after_return else 0)) <= w.end
        ]
        cheapest = min(inside, key=lambda o: o.price_per_person) if inside else None
        win_out.append(WindowOut(
            start=w.start, end=w.end, days_off=w.days_off, leave_days=w.leave_days, ratio=w.ratio,
            holidays=w.holidays, offers_count=len(inside),
            cheapest_pp=cheapest.price_per_person if cheapest else None,
            cheapest_offer_id=str(cheapest.id) if cheapest else None,
        ))

    if q.window_start and q.window_end:
        tail = timedelta(days=1 if q.buffer_after_return else 0)
        fitting = [
            (o, f) for o, f in fitting
            if o.departure_date >= q.window_start and o.return_date + tail <= q.window_end
        ]
    key = SORTS[q.sort]
    fitting.sort(key=lambda of: key(of[1], float(of[0].price_per_person)))
    seen: set[tuple] = set()
    out: list[FitOffer] = []
    for o, fit in fitting:
        k = package_key(o)
        if k in seen:
            continue
        seen.add(k)
        out.append(FitOffer(offer=OfferResponse.model_validate(o), fit=fit))
        if len(out) >= q.limit:
            break

    if not rows:
        notes.append("Brak ofert w tym zakresie dat i filtrów.")
    elif not fitting:
        notes.append(f"Żadna oferta nie mieści się w {q.leave_days} dniach urlopu. Zwiększ liczbę dni albo skróć wyjazd.")
    return PlanResponse(
        windows=win_out, offers=out, offers_considered=len(rows), offers_fitting=len(fitting),
        truncated=truncated, date_from=date_from, date_to=date_to, notes=notes,
    )
