"""Who travels: the party a price was computed for.

Package prices depend on how many people go and on the children's exact ages (an infant
often flies almost free, a 12-year-old pays nearly as much as an adult). Providers price
the party from birth dates, so a family search sends birth dates and a price is only ever
compared with prices for the same party.

- ``Party`` is what we ask a provider for: adults + children's birth dates.
- ``party_key`` is stored on every offer row. ``""`` means the provider's default listing
  (usually 2 adults); a family import stores ``"2+2:4,9"`` (adults + children: ages on the
  departure day, as the provider's own data reports them).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

ADULT_AGE = 18
# Birth date sent for adults. Providers only use it to check "adult"; Rainbow's own
# default is ~30 years old.
ADULT_BIRTH_DATE = date(1990, 1, 1)
# Providers whose search takes the children's birth dates (checked live Dec 2026; TUI via
# its JSON search API; Exim, Grecos and Anex via their JSON endpoints). Wakacje.pl blocks
# automated requests, so it has no family prices.
FAMILY_PRICING_PROVIDERS = frozenset({"itaka", "rainbow", "tui", "exim", "grecos", "anex"})


def age_on(birth: date, day: date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 Feb
        return day.replace(year=day.year - years, day=28)


def birth_date_for_age(age: int, today: date) -> date:
    """A birth date that keeps the child at ``age`` for the next ~12 months.

    Used only when the profile has ages but no birth dates. The date is anchored to the
    1st of the current month so it does not move every day (a moving date would change the
    search, and so the price history, daily)."""
    anchor = today.replace(day=1)
    return _years_before(anchor, age)


@dataclass(frozen=True)
class Party:
    adults: int
    child_birth_dates: tuple[date, ...] = field(default_factory=tuple)

    @property
    def children(self) -> int:
        return len(self.child_birth_dates)

    @property
    def is_default(self) -> bool:
        """Same as the providers' default listing (2 adults, no children)."""
        return self.adults == 2 and not self.child_birth_dates

    def ages_on(self, day: date) -> list[int]:
        return sorted(age_on(b, day) for b in self.child_birth_dates)

    def label(self) -> str:
        if not self.child_birth_dates:
            return f"{self.adults} dorosłych"
        return f"{self.adults} dorosłych + {self.children} dzieci"

    def as_dict(self) -> dict:
        return {
            "adults": self.adults,
            "child_birth_dates": [d.isoformat() for d in self.child_birth_dates],
        }

    @classmethod
    def from_dict(cls, raw: dict | None) -> Party | None:
        if not raw:
            return None
        try:
            adults = int(raw.get("adults") or 0)
            births = tuple(
                sorted(date.fromisoformat(str(d)[:10]) for d in raw.get("child_birth_dates") or [])
            )
        except (TypeError, ValueError):
            return None
        if adults <= 0:
            return None
        return cls(adults=adults, child_birth_dates=births)


def party_from_preferences(prefs, today: date | None = None) -> Party | None:
    """The profile's party, or None when it is the default 2 adults (nothing extra to import)
    or family pricing is switched off."""
    today = today or date.today()
    if not getattr(prefs, "family_pricing", True):
        return None
    adults = int(getattr(prefs, "adults", 2) or 2)
    children = int(getattr(prefs, "children", 0) or 0)
    births: list[date] = list(getattr(prefs, "child_birth_dates", None) or [])[:children]
    if len(births) < children:
        # Without a birth date for every child, use the ages the profile gives
        # ("wiek w dniu wyjazdu") for all of them.
        ages = list(getattr(prefs, "child_ages", None) or [])[:children]
        if len(ages) < children:
            return None  # a child without age or birth date: cannot price honestly
        births = [birth_date_for_age(int(a), today) for a in ages]
    party = Party(adults=adults, child_birth_dates=tuple(sorted(births)))
    return None if party.is_default else party


def party_key(adults: int, children: int, child_ages: Sequence[int] | None) -> str:
    """Key stored on offers priced for an explicit party (see module docstring)."""
    ages = ",".join(str(a) for a in sorted(child_ages or []))
    return f"{adults}+{children}" + (f":{ages}" if ages else "")


def party_key_periods(party: Party, start: date, end: date) -> list[tuple[date, date, str]]:
    """Departure-date ranges [from, to] and the party_key a price for ``party`` has on them.

    Children's ages (and so the key) change on their birthdays; between birthdays the key
    is constant. Used to select only prices for exactly this family, never for the same
    number of children of other ages (e.g. after the profile's ages were edited)."""
    cuts = {start}
    for birth in party.child_birth_dates:
        for year in range(start.year, end.year + 1):
            try:
                day = birth.replace(year=year)
            except ValueError:  # 29 Feb: the age changes on 1 Mar
                day = date(year, 3, 1)
            if start < day <= end:
                cuts.add(day)
    points = sorted(cuts)
    periods = []
    for i, frm in enumerate(points):
        to = points[i + 1] - timedelta(days=1) if i + 1 < len(points) else end
        periods.append((frm, to, party_key(party.adults, party.children, party.ages_on(frm))))
    return periods
