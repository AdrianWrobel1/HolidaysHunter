"""Polish demand calendar: school breaks and long weekends that move package-holiday prices.

Season classes (one per departure date, most specific wins):

* ``ferie``        winter school break; ``ferie_share`` = share of Polish pupils on break
                   (three voivodeship groups since 2026/27, weighted by population)
* ``christmas``    school Christmas break / New Year
* ``easter``       school Easter break
* ``majowka``      1-3 May long weekend (+ bridge days)
* ``summer_peak``  school summer holidays, 1 Jul - 31 Aug (peak = last week of Jul - mid Aug)
* ``shoulder``     June before school ends, September, the rest of the summer half-year
* ``off``          everything else

Price multipliers per class (relative to ``off`` = 1.00) start from published Polish
market data (docs/deal-model.md, section 3) and are re-estimated from our own data with a
repeat-sales estimator in seasonality.py. They are priors, not truths.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Population (mln, GUS 2024, rounded) as a proxy for the number of pupils per voivodeship.
VOIVODESHIP_WEIGHT: dict[str, float] = {
    "mazowieckie": 5.51, "śląskie": 4.33, "wielkopolskie": 3.49, "małopolskie": 3.43,
    "dolnośląskie": 2.87, "łódzkie": 2.38, "pomorskie": 2.36, "podkarpackie": 2.08,
    "lubelskie": 2.02, "kujawsko-pomorskie": 2.00, "zachodniopomorskie": 1.63,
    "warmińsko-mazurskie": 1.37, "świętokrzyskie": 1.18, "podlaskie": 1.16,
    "lubuskie": 0.98, "opolskie": 0.95,
}

# Winter breaks by school year. Source: MEN, kalendarz roku szkolnego 2026/2027
# (portaloswiatowy.pl, Dec 2026). Add a year here when MEN publishes it.
FERIE: dict[int, list[tuple[date, date, tuple[str, ...]]]] = {
    2027: [
        (date(2027, 1, 18), date(2027, 1, 31),
         ("podkarpackie", "podlaskie", "dolnośląskie", "łódzkie", "śląskie", "opolskie")),
        (date(2027, 2, 1), date(2027, 2, 14),
         ("mazowieckie", "pomorskie", "świętokrzyskie", "lubelskie")),
        (date(2027, 2, 15), date(2027, 2, 28),
         ("lubuskie", "kujawsko-pomorskie", "warmińsko-mazurskie", "wielkopolskie",
          "zachodniopomorskie", "małopolskie")),
    ],
}

# Fallback for years without a published schedule: 6 weeks from 18 Jan, a third of pupils each day.
FERIE_FALLBACK_START = (1, 18)
FERIE_FALLBACK_WEEKS = 6

SEASON_CLASSES = ("ferie", "christmas", "easter", "majowka", "summer_peak", "shoulder", "off")

# Prior multipliers vs "off" (docs/deal-model.md §3): March is ~27% cheaper than ferie
# (Wakacje.pl 2025) -> ferie ~1.37; Sep ~10% and Oct ~20% below Aug -> Aug ~1.25 vs Oct;
# June up to 20% below Aug -> shoulder ~1.05.
PRIOR_MULTIPLIER: dict[str, float] = {
    "ferie": 1.30,
    "christmas": 1.30,
    "easter": 1.15,
    "majowka": 1.12,
    "summer_peak": 1.25,
    "shoulder": 1.05,
    "off": 1.00,
}


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm, Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def last_school_day(year: int) -> date:
    """School year ends on the last Friday of June (Polish rule since 2017 with exceptions)."""
    d = date(year, 6, 30)
    while d.weekday() != 4:
        d -= timedelta(days=1)
    return d


def ferie_share(d: date) -> float:
    """Share (0-1) of pupils that have winter break on day d."""
    total = sum(VOIVODESHIP_WEIGHT.values())
    groups = FERIE.get(d.year)
    if groups:
        on = 0.0
        for start, end, voivodeships in groups:
            if start <= d <= end:
                on += sum(VOIVODESHIP_WEIGHT[v] for v in voivodeships)
        return on / total
    start = date(d.year, *FERIE_FALLBACK_START)
    end = start + timedelta(weeks=FERIE_FALLBACK_WEEKS) - timedelta(days=1)
    return 1 / 3 if start <= d <= end else 0.0


def ferie_dates(voivodeship: str, year: int) -> tuple[date, date] | None:
    for start, end, voivodeships in FERIE.get(year, []):
        if voivodeship in voivodeships:
            return start, end
    return None


@dataclass(frozen=True)
class DemandDay:
    season: str
    ferie_share: float
    peak: bool  # inside the absolute peak of its season


def classify(d: date) -> DemandDay:
    share = ferie_share(d)
    if share > 0:
        return DemandDay("ferie", round(share, 3), share >= 0.34)
    if (d.month == 12 and d.day >= 20) or (d.month == 1 and d.day <= 6):
        return DemandDay("christmas", 0.0, (d.month == 12 and d.day >= 27) or d.month == 1)
    e = easter(d.year)
    if e - timedelta(days=4) <= d <= e + timedelta(days=2):
        return DemandDay("easter", 0.0, e - timedelta(days=2) <= d <= e)
    if (d.month == 4 and d.day >= 28) or (d.month == 5 and d.day <= 4):
        return DemandDay("majowka", 0.0, d.month == 5 and d.day <= 2)
    if d.month in (7, 8) or (d.month == 6 and d > last_school_day(d.year)):
        peak = (d.month == 7 and d.day >= 25) or (d.month == 8 and d.day <= 15)
        return DemandDay("summer_peak", 0.0, peak)
    if d.month in (5, 6, 9):
        return DemandDay("shoulder", 0.0, False)
    return DemandDay("off", 0.0, False)


def season_of(d: date) -> str:
    return classify(d).season


def is_high_season(d: date) -> bool:
    """Seasons where waiting for last minute historically did NOT pay off (2024-2026 data)."""
    return season_of(d) in ("ferie", "christmas", "summer_peak", "easter", "majowka")
