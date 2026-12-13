"""Vacation-days optimizer: Polish days off, leave days per trip, best windows, API."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete

from app.database.base import Base
from app.database.session import async_session_factory, engine
from app.main import app
from app.models.offer import Offer
from app.vacation.days_off import WorkSchedule, holiday_name, public_holidays, school_break
from app.vacation.optimizer import TripOptions, best_windows, free_block, trip_fit


def _trip(dep: date, nights: int, out=None, back=None, price=2000):
    return SimpleNamespace(
        departure_date=dep, return_date=dep + timedelta(days=nights), duration_nights=nights,
        outbound_time=out, return_time=back, price_per_person=Decimal(price),
    )


def test_public_holidays_2027():
    h = public_holidays(2027)
    assert len(h) == 14
    assert h[date(2027, 3, 28)] == "Wielkanoc" and h[date(2027, 3, 29)] == "Poniedziałek Wielkanocny"
    assert h[date(2027, 5, 16)] == "Zielone Świątki"  # Easter + 49
    assert h[date(2027, 5, 27)] == "Boże Ciało"  # Easter + 60, a Thursday
    assert h[date(2027, 12, 24)] == "Wigilia"  # day off since 2025
    assert holiday_name(date(2024, 12, 24)) is None


def test_school_breaks():
    assert school_break(date(2027, 1, 20), "śląskie") == "ferie zimowe"
    assert school_break(date(2027, 1, 20), "mazowieckie") is None
    assert school_break(date(2027, 2, 3), "mazowieckie") == "ferie zimowe"
    assert school_break(date(2027, 7, 10), None) == "wakacje"
    assert school_break(date(2027, 6, 25), None) is None  # last school day (Fri)
    assert school_break(date(2027, 3, 25), None) == "przerwa wielkanocna"  # Thursday before Easter
    assert school_break(date(2026, 12, 28), None) == "przerwa świąteczna"


def test_majowka_trip_costs_four_days_and_gives_nine_off():
    # Sat 1 May 2027 -> Sat 8 May; 3 May is a holiday (Monday)
    fit = trip_fit(_trip(date(2027, 5, 1), 7), WorkSchedule())
    assert fit["leave_days"] == 4
    assert fit["leave_dates"] == ["2027-05-04", "2027-05-05", "2027-05-06", "2027-05-07"]
    assert (fit["block_start"], fit["block_end"], fit["days_off"]) == ("2027-05-01", "2027-05-09", 9)
    assert fit["ratio"] == 2.25
    assert "Święto Konstytucji 3 Maja" in fit["holidays"]


def test_fly_after_work_and_buffer_day():
    # Wednesday departure at 20:00, work ends 16:00 -> the departure day is not leave
    trip = _trip(date(2027, 6, 9), 4, out="20:00", back="12:00")
    plain = trip_fit(trip, WorkSchedule())
    after_work = trip_fit(trip, WorkSchedule(), TripOptions(work_end="16:00"))
    assert plain["leave_days"] == 3 and after_work["leave_days"] == 2
    # return Sunday 13 Jun, Monday is a working day -> +1 with the buffer option
    buf = trip_fit(trip, WorkSchedule(), TripOptions(buffer_after_return=True))
    assert buf["leave_days"] == 4 and buf["block_end"] == "2027-06-14"


def test_custom_schedule_and_days_off():
    # works Tue-Sat; Monday and Sunday free
    sched = WorkSchedule(workdays=frozenset({1, 2, 3, 4, 5}), extra_days_off=frozenset({date(2027, 9, 8)}))
    fit = trip_fit(_trip(date(2027, 9, 6), 7), sched)  # Mon 6 -> Mon 13 Sep
    # working days inside: Tue 7, Thu 9, Fri 10, Sat 11 (Wed 8 is an extra day off)
    assert fit["leave_days"] == 4
    assert free_block(date(2027, 9, 6), date(2027, 9, 13), sched)[0] == date(2027, 9, 5)


def test_school_only_flags_school_days():
    fit = trip_fit(_trip(date(2027, 6, 20), 7), WorkSchedule(), TripOptions(school_only=True))
    assert fit["school_ok"] is False and fit["notes"]
    ok = trip_fit(_trip(date(2027, 7, 3), 7), WorkSchedule(), TripOptions(school_only=True))
    assert ok["school_ok"] is True and ok["school_breaks"] == ["wakacje"]


def test_best_windows_finds_bridges():
    wins = best_windows(WorkSchedule(), 4, date(2027, 4, 1), date(2027, 6, 30), min_days=6, max_days=12)
    spans = {(w.start, w.end): (w.days_off, w.leave_days) for w in wins}
    assert spans[(date(2027, 5, 1), date(2027, 5, 9))] == (9, 4)  # majówka
    assert spans[(date(2027, 5, 22), date(2027, 5, 30))] == (9, 4)  # Boże Ciało (Thu 27 May)
    for w in wins:
        assert w.leave_days <= 4 and w.days_off >= 6
        # maximal: the days around are working days
        assert not WorkSchedule().is_free(w.start - timedelta(days=1))
        assert not WorkSchedule().is_free(w.end + timedelta(days=1))
    # no overlaps
    ws = sorted(wins, key=lambda w: w.start)
    assert all(a.end < b.start for a, b in zip(ws, ws[1:], strict=False))


def test_best_windows_school_only():
    wins = best_windows(
        WorkSchedule(), 5, date(2027, 1, 1), date(2027, 3, 1), min_days=6, max_days=16,
        school_only=True, voivodeship="mazowieckie",
    )
    assert wins and all(date(2027, 1, 30) <= w.start and w.end <= date(2027, 2, 14) or w.end <= date(2027, 1, 6) for w in wins)


# --- API ------------------------------------------------------------------------------------


@pytest.fixture
async def country():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    name = "Urlopland" + uuid.uuid4().hex[:6]
    yield name
    async with async_session_factory() as s:
        await s.execute(delete(Offer).where(Offer.country == name))
        await s.commit()


def _offer(country, dep, nights, price, hotel):
    now = datetime.now(UTC)
    return Offer(
        external_id=uuid.uuid4().hex, provider="itaka", title=hotel, country=country, region="R",
        hotel_name=hotel, hotel_stars=4, hotel_rating=8.0, departure_date=dep,
        return_date=dep + timedelta(days=nights), duration_nights=nights, departure_city="Katowice",
        adults=2, children=0, meal_type="all_inclusive", transport_type="flight",
        price_total=Decimal(price) * 2, price_per_person=Decimal(price),
        offer_url=f"https://www.itaka.pl/{uuid.uuid4().hex}", is_available=True,
        first_seen_at=now, last_seen_at=now,
    )


def _next_weekday(d: date, wd: int) -> date:
    return d + timedelta(days=(wd - d.weekday()) % 7)


async def test_plan_api_ranks_by_leave_efficiency(country):
    base = _next_weekday(datetime.now(UTC).date() + timedelta(days=30), 5)  # a Saturday
    async with async_session_factory() as s:
        s.add_all([
            _offer(country, base, 7, 2500, "Sobota-Sobota"),  # Sat->Sat: 5 leave days, 9 off
            _offer(country, base + timedelta(days=2), 7, 1900, "Poniedzialek"),  # Mon->Mon: 6 leave
            _offer(country, base + timedelta(days=6), 4, 2100, "Piatek-Wtorek"),  # Fri->Tue: 3 leave
        ])
        await s.commit()
    body = {"leave_days": 5, "countries": [country], "nights_min": 3, "nights_max": 8,
            "date_from": str(base - timedelta(days=1)), "date_to": str(base + timedelta(days=30))}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/vacation/plan", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
        names = [o["offer"]["hotel_name"] for o in data["offers"]]
        # Monday trip needs 6 leave days > 5 -> excluded
        assert "Poniedzialek" not in names and set(names) == {"Sobota-Sobota", "Piatek-Wtorek"}
        fits = {o["offer"]["hotel_name"]: o["fit"] for o in data["offers"]}
        assert fits["Sobota-Sobota"]["leave_days"] <= 5
        assert data["windows"] and data["offers_fitting"] == 2
        r = await c.post("/api/vacation/plan", json={**body, "sort": "price"})
        assert [o["offer"]["hotel_name"] for o in r.json()["offers"]][0] == "Piatek-Wtorek"
        win = {**body, "window_start": str(base + timedelta(days=5)), "window_end": str(base + timedelta(days=12))}
        r = await c.post("/api/vacation/plan", json=win)
        assert [o["offer"]["hotel_name"] for o in r.json()["offers"]] == ["Piatek-Wtorek"]
        cal = await c.get("/api/vacation/calendar", params={"year": 2027, "voivodeship": "śląskie"})
        assert cal.status_code == 200 and len(cal.json()["holidays"]) == 14


def test_school_only_weekend_before_ferie_is_not_school():
    # Sat 16 - Sun 24 Jan 2027, ferie in śląskie start Mon 18 Jan
    opts = TripOptions(school_only=True, voivodeship="śląskie")
    fit = trip_fit(_trip(date(2027, 1, 16), 8), WorkSchedule(), opts)
    assert fit["school_ok"] is True
    wins = best_windows(
        WorkSchedule(), 10, date(2027, 1, 10), date(2027, 2, 10), min_days=6, max_days=16,
        school_only=True, voivodeship="śląskie",
    )
    assert any(w.start == date(2027, 1, 16) for w in wins)  # the weekend before ferie counts


def test_worked_departure_day_does_not_join_the_weekend_before():
    # Monday 7 Jun 2027 at 20:00 after work, back Monday 14 Jun
    fit = trip_fit(_trip(date(2027, 6, 7), 7, out="20:00"), WorkSchedule(), TripOptions(work_end="16:00"))
    assert fit["block_start"] == "2027-06-08"
    assert fit["days_off"] == 7 and fit["leave_days"] == 5  # Tue 8 .. Mon 14; leave Tue-Fri + Mon 14
