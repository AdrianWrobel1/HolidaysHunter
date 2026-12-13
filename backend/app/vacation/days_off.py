"""Polish days off: public holidays, school breaks and the person's own work schedule.

Public holidays (ustawa o dniach wolnych od pracy, with 24 December since 2025):
1 Jan, 6 Jan, Easter Sunday and Monday, 1 May, 3 May, Pentecost Sunday, Corpus Christi,
15 Aug, 1 Nov, 11 Nov, 24-26 Dec.

School breaks (rozporządzenie MEN o organizacji roku szkolnego): winter Christmas break
23-31 Dec, winter break (ferie) per voivodeship (app.deals.calendar_pl.FERIE), spring
Easter break Thursday before Easter - Tuesday after, summer from the day after the last
school day (last Friday of June) to 31 Aug.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

from app.deals.calendar_pl import FERIE, easter, ferie_dates, last_school_day

VOIVODESHIPS: tuple[str, ...] = (
    "dolnośląskie", "kujawsko-pomorskie", "lubelskie", "lubuskie", "łódzkie", "małopolskie",
    "mazowieckie", "opolskie", "podkarpackie", "podlaskie", "pomorskie", "śląskie",
    "świętokrzyskie", "warmińsko-mazurskie", "wielkopolskie", "zachodniopomorskie",
)


@lru_cache(maxsize=32)
def public_holidays(year: int) -> dict[date, str]:
    e = easter(year)
    days = {
        date(year, 1, 1): "Nowy Rok",
        date(year, 1, 6): "Trzech Króli",
        e: "Wielkanoc",
        e + timedelta(days=1): "Poniedziałek Wielkanocny",
        date(year, 5, 1): "Święto Pracy",
        date(year, 5, 3): "Święto Konstytucji 3 Maja",
        e + timedelta(days=49): "Zielone Świątki",
        e + timedelta(days=60): "Boże Ciało",
        date(year, 8, 15): "Wniebowzięcie NMP",
        date(year, 11, 1): "Wszystkich Świętych",
        date(year, 11, 11): "Święto Niepodległości",
        date(year, 12, 25): "Boże Narodzenie",
        date(year, 12, 26): "Drugi dzień Bożego Narodzenia",
    }
    if year >= 2025:
        days[date(year, 12, 24)] = "Wigilia"
    return days


def holiday_name(d: date) -> str | None:
    return public_holidays(d.year).get(d)


def school_break(d: date, voivodeship: str | None) -> str | None:
    """Name of the school break on day d (None = school day or unknown)."""
    if (d.month == 12 and d.day >= 23) or (d.month == 1 and d.day == 1):
        return "przerwa świąteczna"
    e = easter(d.year)
    if e - timedelta(days=3) <= d <= e + timedelta(days=2):
        return "przerwa wielkanocna"
    if d > last_school_day(d.year) and (d.month in (6, 7, 8)):
        return "wakacje"
    if voivodeship:
        span = ferie_dates(voivodeship, d.year)
        if span and span[0] <= d <= span[1]:
            return "ferie zimowe"
    return None


def school_free(d: date, voivodeship: str | None) -> bool:
    """No lessons on day d: a school break, a weekend or a public holiday."""
    return d.weekday() >= 5 or bool(holiday_name(d)) or bool(school_break(d, voivodeship))


def ferie_known(year: int) -> bool:
    return year in FERIE


@dataclass(frozen=True)
class WorkSchedule:
    """When the person works. weekdays: 0 = Monday ... 6 = Sunday."""

    workdays: frozenset[int] = frozenset({0, 1, 2, 3, 4})
    extra_days_off: frozenset[date] = frozenset()
    extra_workdays: frozenset[date] = frozenset()
    holidays_off: bool = True  # public holidays are days off (false: e.g. shops, hospitals)

    def is_free(self, d: date) -> bool:
        if d in self.extra_workdays:
            return False
        if d in self.extra_days_off:
            return True
        if self.holidays_off and holiday_name(d):
            return True
        return d.weekday() not in self.workdays


@dataclass
class DayInfo:
    day: date
    free: bool
    reason: str | None = None  # "weekend", holiday name, "wolne", None for a working day
    school: str | None = None


def describe(d: date, schedule: WorkSchedule, voivodeship: str | None = None) -> DayInfo:
    reason: str | None = None
    if d in schedule.extra_workdays:
        reason = None
    elif d in schedule.extra_days_off:
        reason = "wolne"
    elif schedule.holidays_off and (name := holiday_name(d)):
        reason = name
    elif d.weekday() not in schedule.workdays:
        reason = "weekend" if d.weekday() >= 5 else "dzień wolny w grafiku"
    return DayInfo(d, schedule.is_free(d), reason, school_break(d, voivodeship))


@dataclass
class Window:
    start: date
    end: date
    leave_days: int
    holidays: list[str] = field(default_factory=list)

    @property
    def days_off(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def ratio(self) -> float:
        return round(self.days_off / max(self.leave_days, 1), 2)
