"""One name per departure airport.

Every agency spells Polish airports its own way ("Warszawa", "Warszawa - Chopin",
"Warszawa-Okęcie", "Warszawa Chopin"), so filters used to show three chips for
one airport. ``canonical_airport`` maps a provider's name onto one display name.

Warszawa-Modlin stays separate on purpose: it is a different airport, 40 km
from the city, with different flights.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable

# canonical name -> words that identify it (compared without accents, lowercase).
# Order matters: Modlin is checked before plain "warszawa".
_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Warszawa-Modlin", ("modlin",)),
    ("Warszawa", ("warszawa", "warsaw", "chopin", "okecie", "waw")),
    ("Katowice", ("katowice", "pyrzowice", "ktw")),
    ("Kraków", ("krakow", "balice", "krk")),
    ("Gdańsk", ("gdansk", "rebiechowo", "gdn")),
    ("Wrocław", ("wroclaw", "strachowice", "wro")),
    ("Poznań", ("poznan", "lawica", "poz")),
    ("Łódź", ("lodz", "lublinek")),
    ("Rzeszów", ("rzeszow", "jasionka", "rze")),
    ("Lublin", ("lublin", "swidnik")),
    ("Bydgoszcz", ("bydgoszcz", "szwederowo", "byd")),
    ("Szczecin", ("szczecin", "goleniow", "szz")),
    ("Olsztyn-Mazury", ("olsztyn", "szymany", "mazury")),
    ("Zielona Góra", ("zielona gora", "babimost")),
    ("Radom", ("radom",)),
]


def _plain(text: str) -> str:
    text = text.replace("ł", "l").replace("Ł", "L")
    norm = unicodedata.normalize("NFKD", text)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def canonical_airport(name: str | None) -> str:
    """Display name for a provider's airport name; unknown names are returned tidied."""
    if not name:
        return ""
    plain = _plain(name)
    words = set(plain.replace("-", " ").replace("(", " ").replace(")", " ").split())
    for canonical, keys in _RULES:
        for key in keys:
            # short codes must be whole words ("waw"), names may be substrings
            if (len(key) <= 3 and key in words) or (len(key) > 3 and key in plain):
                return canonical
    return " ".join(name.split())


def group_airports(raw_names: Iterable[str]) -> dict[str, list[str]]:
    """canonical name -> provider spellings seen in the data."""
    groups: dict[str, list[str]] = {}
    for raw in raw_names:
        if not raw:
            continue
        groups.setdefault(canonical_airport(raw), [])
        if raw not in groups[canonical_airport(raw)]:
            groups[canonical_airport(raw)].append(raw)
    return {k: sorted(v) for k, v in sorted(groups.items(), key=lambda kv: kv[0])}


def expand_airports(selected: Iterable[str], raw_names: Iterable[str]) -> list[str]:
    """Raw names in the data that belong to any selected airport (canonical or raw spelling)."""
    wanted = {canonical_airport(s) for s in selected if s and s.strip()}
    return [r for r in raw_names if isinstance(r, str) and r and canonical_airport(r) in wanted]


def same_airport(a: str | None, b: str | None) -> bool:
    if not isinstance(a, str) or not isinstance(b, str):
        return a == b and a is not None
    return bool(a and b) and canonical_airport(a) == canonical_airport(b)
