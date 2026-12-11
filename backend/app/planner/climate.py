"""Approximate climate data used to turn "ciepło" into concrete destinations.

Values are rounded long-term average daily maximum air temperatures (°C) for a
typical resort area of each destination, January..December. They are coarse
climatology, good enough to tell "warm in March" from "cold in March", and are
always presented to the user as approximate.
"""

from __future__ import annotations

from datetime import date

# Country (canonical Polish name) -> 12 monthly average max temperatures.
COUNTRY_MAX_TEMP_C: dict[str, tuple[int, ...]] = {
    "Hiszpania": (17, 18, 20, 22, 25, 29, 31, 31, 28, 24, 20, 18),  # Costa del Sol
    "Grecja": (16, 16, 18, 21, 25, 28, 30, 30, 27, 24, 21, 18),  # Kreta
    "Turcja": (15, 16, 19, 22, 27, 32, 35, 35, 31, 27, 21, 17),  # Antalya
    "Egipt": (22, 23, 26, 29, 33, 35, 36, 36, 34, 31, 27, 23),  # Hurghada
    "Bułgaria": (6, 8, 11, 16, 22, 26, 29, 29, 24, 19, 13, 8),  # Warna
    "Chorwacja": (11, 12, 15, 19, 24, 28, 31, 31, 26, 21, 16, 12),  # Split
    "Cypr": (17, 17, 19, 23, 27, 31, 33, 34, 31, 28, 23, 19),  # Larnaka
    "Tunezja": (16, 18, 20, 23, 27, 31, 33, 34, 31, 27, 22, 18),  # Djerba
    "Albania": (12, 13, 16, 19, 24, 28, 31, 31, 27, 23, 18, 14),  # Durrës
    "Włochy": (15, 15, 17, 20, 24, 28, 31, 31, 28, 24, 20, 16),  # Sycylia
    "Czarnogóra": (12, 13, 16, 19, 23, 27, 30, 30, 26, 22, 17, 13),  # Budva
    "Portugalia": (16, 17, 19, 21, 23, 27, 29, 29, 27, 23, 19, 17),  # Algarve
    "Dominikana": (29, 29, 30, 30, 31, 31, 32, 32, 32, 31, 30, 29),  # Punta Cana
    "Malediwy": (30, 30, 31, 31, 31, 31, 30, 30, 30, 30, 30, 30),
    "Meksyk": (28, 29, 30, 31, 32, 32, 33, 33, 32, 31, 30, 28),  # Cancún
    "Zjednoczone Emiraty Arabskie": (24, 25, 29, 33, 38, 40, 41, 41, 39, 35, 30, 26),
    "Tanzania": (32, 32, 32, 30, 29, 29, 28, 28, 29, 30, 31, 32),  # Zanzibar
    # Some providers (Itaka) store the Canaries as their own "country".
    "Wyspy Kanaryjskie": (21, 21, 22, 23, 24, 26, 27, 28, 28, 26, 24, 22),
}

# Regions whose climate differs a lot from their country's reference resort.
REGION_MAX_TEMP_C: dict[str, tuple[int, ...]] = {
    "Wyspy Kanaryjskie": (21, 21, 22, 23, 24, 26, 27, 28, 28, 26, 24, 22),
}
CANARY_REGIONS = {
    "teneryfa",
    "gran canaria",
    "fuerteventura",
    "lanzarote",
    "wyspy kanaryjskie",
    "la palma",
    "la gomera",
}


def max_temp(country: str, region: str | None, month: int) -> int | None:
    """Approximate average daily max temperature for a destination in a month."""
    if region and region.strip().lower() in CANARY_REGIONS:
        return REGION_MAX_TEMP_C["Wyspy Kanaryjskie"][month - 1]
    temps = COUNTRY_MAX_TEMP_C.get(country)
    return temps[month - 1] if temps else None


def months_between(start: date, end: date) -> list[int]:
    """Calendar months touched by [start, end] (max 12)."""
    months: list[int] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month) and len(months) < 12:
        months.append(m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


def warm_countries(min_temp_c: int, months: list[int]) -> list[str]:
    """Countries whose reference resort reaches ``min_temp_c`` in every given month."""
    return [
        country
        for country, temps in COUNTRY_MAX_TEMP_C.items()
        if all(temps[m - 1] >= min_temp_c for m in months)
    ]
