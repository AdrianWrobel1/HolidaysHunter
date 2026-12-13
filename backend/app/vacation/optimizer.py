"""How much rest a trip gives for the leave days it costs, and the best date windows.

Definitions (also shown in the app):

* leave days ("dni urlopu"): working days, per the person's schedule, between the departure
  day and the return day (both included). With ``buffer_after_return`` the first day after
  the return also counts when it is a working day. A departure day is free when the flight
  leaves at least ``after_work_gap_h`` hours after ``work_end`` (fly after work).
* days off in a row ("dni wolnego z rzędu"): the trip plus the weekends/holidays that touch
  it on both sides.
* rest days ("pełne dni wypoczynku"): usable days at the hotel given flight times
  (app.deals.value.flight_quality); nights when the times are unknown.
* ratio: days off in a row per leave day (leave 0 counts as 1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.deals.value import flight_quality
from app.vacation.days_off import (
    Window,
    WorkSchedule,
    ferie_known,
    holiday_name,
    school_break,
    school_free,
)


@dataclass(frozen=True)
class TripOptions:
    buffer_after_return: bool = False
    work_end: str | None = None  # "16:00": fly after work on a working day without taking leave
    after_work_gap_h: float = 2.5  # time to get from work to the airport and check in
    school_only: bool = False
    voivodeship: str | None = None


def _minutes(hhmm: str | None) -> int | None:
    if not hhmm or ":" not in hhmm:
        return None
    try:
        h, m = hhmm.split(":", 1)
        return int(h) * 60 + int(m[:2])
    except ValueError:
        return None


def _days(a: date, b: date) -> list[date]:
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def free_block(start: date, end: date, schedule: WorkSchedule, limit: int = 31) -> tuple[date, date]:
    """Extend [start, end] over the free days that touch it."""
    s, e = start, end
    for _ in range(limit):
        if not schedule.is_free(s - timedelta(days=1)):
            break
        s -= timedelta(days=1)
    for _ in range(limit):
        if not schedule.is_free(e + timedelta(days=1)):
            break
        e += timedelta(days=1)
    return s, e


def trip_fit(offer: Any, schedule: WorkSchedule, opts: TripOptions = TripOptions()) -> dict:
    dep: date = offer.departure_date
    ret: date = offer.return_date
    days = _days(dep, ret)
    leave = [d for d in days if not schedule.is_free(d)]
    notes: list[str] = []

    out_min = _minutes(getattr(offer, "outbound_time", None))
    end_min = _minutes(opts.work_end)
    worked_departure = False
    if leave and leave[0] == dep and out_min is not None and end_min is not None:
        if out_min >= end_min + opts.after_work_gap_h * 60:
            leave = leave[1:]
            worked_departure = True
            notes.append(f"Wylot o {offer.outbound_time}: w dniu wylotu pracujesz, bez urlopu.")

    end = ret
    if opts.buffer_after_return and not schedule.is_free(ret + timedelta(days=1)):
        leave.append(ret + timedelta(days=1))
        end = ret + timedelta(days=1)
        notes.append("Dzień po powrocie wzięty na odpoczynek.")

    if worked_departure and end > dep:
        # the departure day is worked, so the days off in a row start the day after
        block_start, block_end = free_block(dep + timedelta(days=1), end, schedule)
        block_start = max(block_start, dep + timedelta(days=1))
    else:
        block_start, block_end = free_block(dep, end, schedule)
    days_off = (block_end - block_start).days + 1
    holidays = sorted({n for d in _days(block_start, block_end) if (n := holiday_name(d))})

    fq = flight_quality(offer)
    rest_days = fq["effective_days"] if fq else float(offer.duration_nights)

    school_names = [school_break(d, opts.voivodeship) for d in days]
    school_days = [d for d in days if not school_free(d, opts.voivodeship)]
    school_ok = not school_days
    if opts.school_only and not school_ok:
        missing = len(school_days)
        notes.append(f"{missing} dni wyjazdu wypada w dni szkolne.")
    if opts.school_only and not ferie_known(dep.year) and dep.month in (1, 2):
        notes.append(f"Brak oficjalnych dat ferii na {dep.year} r., sprawdź w kuratorium.")

    n_leave = len(leave)
    return {
        "leave_days": n_leave,
        "leave_dates": [d.isoformat() for d in leave],
        "block_start": block_start.isoformat(),
        "block_end": block_end.isoformat(),
        "days_off": days_off,
        "rest_days": round(rest_days, 1),
        "ratio": round(days_off / max(n_leave, 1), 2),
        "rest_per_leave": round(rest_days / max(n_leave, 1), 2),
        "holidays": holidays,
        "school_ok": school_ok,
        "school_breaks": sorted({n for n in school_names if n}),
        "flight_times_known": fq is not None,
        "notes": notes,
    }


SORTS = {
    # best use of leave first, then more rest, then cheaper
    "ratio": lambda f, price: (-f["ratio"], -f["rest_days"], price),
    "rest": lambda f, price: (-f["rest_days"], f["leave_days"], price),
    "price": lambda f, price: (price, -f["ratio"]),
    "leave": lambda f, price: (f["leave_days"], -f["rest_days"], price),
}


def best_windows(
    schedule: WorkSchedule,
    leave_budget: int,
    date_from: date,
    date_to: date,
    *,
    min_days: int = 4,
    max_days: int = 21,
    school_only: bool = False,
    voivodeship: str | None = None,
    top: int = 12,
    sort: str = "ratio",
) -> list[Window]:
    """Best non-overlapping periods off work between date_from and date_to.

    A candidate starts the day after a working day and ends the day before a working day
    (it can't be extended for free), costs at most leave_budget leave days and lasts
    min_days..max_days days. Ranked by days off per leave day (sort="ratio") or by length
    (sort="length"), then picked greedily without overlaps.
    """
    if date_to < date_from:
        return []
    span = (date_to - date_from).days + 1
    days = [date_from + timedelta(days=i) for i in range(span)]
    free = [schedule.is_free(d) for d in days]
    school = [school_free(d, voivodeship) for d in days] if school_only else None

    cands: list[Window] = []
    for i, d in enumerate(days):
        if i > 0 and free[i - 1]:
            continue  # not maximal on the left
        if i == 0 and schedule.is_free(d - timedelta(days=1)):
            continue
        leave = 0
        for j in range(i, min(span, i + max_days)):
            if school is not None and not school[j]:
                break
            if not free[j]:
                leave += 1
                if leave > leave_budget:
                    break
            length = j - i + 1
            nxt_free = free[j + 1] if j + 1 < span else schedule.is_free(days[j] + timedelta(days=1))
            if nxt_free and length < max_days and j + 1 < span:
                continue  # not maximal on the right
            if length >= min_days:
                hol = sorted({n for k in range(i, j + 1) if (n := holiday_name(days[k]))})
                cands.append(Window(d, days[j], leave, hol))

    if sort == "length":
        cands.sort(key=lambda w: (-w.days_off, w.leave_days, w.start))
    else:
        cands.sort(key=lambda w: (-w.ratio, -w.days_off, w.start))

    picked: list[Window] = []
    for w in cands:
        if any(not (w.end < p.start or w.start > p.end) for p in picked):
            continue
        picked.append(w)
        if len(picked) >= top:
            break
    return picked
