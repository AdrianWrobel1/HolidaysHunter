"""Helpers shared by provider normalizers.

Rule for every normalizer: a value either comes from the provider's data or it is missing.
Nothing here guesses a default (no "today + 30 days", no "Warszawa", no "All Inclusive").
"""

import re
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.models.enums import MealType

_CENT = Decimal("0.01")


def to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None


def money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def split_price(
    amount: Decimal, persons: int, *, amount_is_per_person: bool
) -> tuple[Decimal, Decimal]:
    """Return (price_total, price_per_person) from one price shown by the provider."""
    if amount_is_per_person:
        return money(amount * persons), money(amount)
    return money(amount), money(amount / persons)


# Order matters: "śniadania i obiadokolacje" must hit half board before "śniadania" hits B&B.
_MEAL_PATTERNS: list[tuple[re.Pattern[str], MealType]] = [
    (re.compile(r"all[\s_-]*inclusive|^(ultra\s+)?ai\b|\bultra\s+ai\b"), MealType.ALL_INCLUSIVE),
    (re.compile(r"3\s*posił|pełne\s+wyżywienie|full[\s_-]*board|^fb$"), MealType.FULL_BOARD),
    (
        re.compile(r"2\s*posił|obiadokolac|half[\s_-]*board|^hb$"),
        MealType.HALF_BOARD,
    ),
    (re.compile(r"śniadani|bed[\s_-]*(and|&)[\s_-]*breakfast|^bb$"), MealType.BED_AND_BREAKFAST),
    (
        re.compile(r"bez\s+wyżywienia|self[\s_-]*catering|własn|^(sc|ov|own|ro)$"),
        MealType.SELF_CATERING,
    ),
]


def resolve_meal_type(raw: str | None) -> MealType:
    """Map a provider's board description to MealType; UNKNOWN when it can't be recognised."""
    if not raw or not str(raw).strip():
        return MealType.UNKNOWN
    cleaned = str(raw).strip().lower()
    try:
        return MealType(cleaned)
    except ValueError:
        pass
    for pattern, meal in _MEAL_PATTERNS:
        if pattern.search(cleaned):
            return meal
    return MealType.UNKNOWN


_PL_TRANSLIT = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


def slugify(text: str) -> str:
    """Slug in the style the Polish travel sites use: "Spa & Wellness" -> "spa-and-wellness"."""
    text = text.translate(_PL_TRANSLIT).replace("&", " and ")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower())
    return text.strip("-")


def rating_to_10(value: Any, scale: float) -> float | None:
    """Convert a customer rating from the provider's scale (/5, /6, /10) to a 0-10 scale."""
    number = to_decimal(value)
    if number is None or number <= 0:
        return None
    return round(float(number) * 10.0 / scale, 1)


def stars_or_none(value: Any) -> float | None:
    number = to_decimal(value)
    if number is None or number <= 0 or number > 5:
        return None
    return float(number)


# Departure windows (days from today) for providers whose search returns the cheapest term
# per hotel inside one date range (Exim, Grecos, Anex). Several shorter windows give a hotel
# one price per period instead of one price for the whole year. Near dates get narrower
# windows because last-minute prices move fastest.
DEFAULT_WINDOWS: tuple[tuple[int, int], ...] = (
    (2, 16),
    (16, 30),
    (30, 60),
    (60, 90),
    (90, 120),
    (120, 150),
    (150, 180),
    (180, 240),
    (240, 300),
)


def departure_windows(
    today: date, windows: tuple[tuple[int, int], ...] = DEFAULT_WINDOWS
) -> list[tuple[date, date]]:
    from datetime import timedelta

    return [(today + timedelta(days=a), today + timedelta(days=b - 1)) for a, b in windows]
