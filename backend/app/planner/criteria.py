"""Turn a natural-language wish into validated TripCriteria.

Gemini proposes the criteria; ``sanitize_criteria`` decides what is accepted.
Anything outside known countries, meal types or sane ranges is dropped, so a
model mistake can narrow or widen the search but never inject arbitrary data.
``parse_with_rules`` is a deterministic fallback used without an API key or
when Gemini fails.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.countries import DEFAULT_COUNTRY_REGIONS, POPULAR_COUNTRIES, normalize_country_name
from app.planner.climate import COUNTRY_MAX_TEMP_C
from app.planner.schemas import MEAL_LABELS_PL, MEAL_VALUES, TripCriteria

# Regexes on diacritics-folded text.
MONTH_PATTERNS = {
    1: r"\bstycz",
    2: r"\blut(y|ego|ym)\b",
    3: r"\bmar(zec|ca|cu)\b",
    4: r"\bkwie",
    5: r"\bmaj(a|u)?\b|\bmajowk",
    6: r"\bczerw",
    7: r"\blip(iec|ca|cu)\b",
    8: r"\bsierp",
    9: r"\bwrze",
    10: r"\bpazdz",
    11: r"\blistop",
    12: r"\bgrud",
}

COUNTRY_ALIASES = {
    "włoszech": "Włochy",
    "wloszech": "Włochy",
    "wlochy": "Włochy",
    "emirat": "Zjednoczone Emiraty Arabskie",
    "dubaj": "Zjednoczone Emiraty Arabskie",
    "zea": "Zjednoczone Emiraty Arabskie",
    "zanzibar": "Tanzania",
}
CANARY_ISLANDS = ["Teneryfa", "Gran Canaria", "Fuerteventura", "Lanzarote", "La Palma", "La Gomera"]

REGION_ALIASES = {
    "krecie": "Kreta",
    "kreta": "Kreta",
    "kretę": "Kreta",
    "rodos": "Rodos",
    "majorce": "Majorka",
    "majorka": "Majorka",
    "majorkę": "Majorka",
    "teneryf": "Teneryfa",
    "zakynth": "Zakynthos",
    "korfu": "Korfu",
    "zanzibar": "Zanzibar",
    "hurghad": "Hurghada",
    "marsa alam": "Marsa Alam",
    "sharm": "Sharm el Sheikh",
    "fuerteventur": "Fuerteventura",
    "lanzarot": "Lanzarote",
    "gran canari": "Gran Canaria",
    "alany": "Alanya",
    "antaly": "Antalya",
    "djerb": "Djerba",
    "kanar": "Wyspy Kanaryjskie",
}


def _fold(text: str) -> str:
    """Lowercase and strip Polish diacritics for matching."""
    text = text.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def known_countries(db_countries: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for c in [*db_countries, *POPULAR_COUNTRIES, *COUNTRY_MAX_TEMP_C]:
        if c and c != "Inne":
            seen[c] = None
    return list(seen)


def _month_range(month: int, today: date, year: int | None = None) -> tuple[date, date]:
    if year is None:
        year = today.year if month >= today.month else today.year + 1
    start = date(year, month, 1)
    if start < today:
        start = today
    end = date(year, month, calendar.monthrange(year, month)[1])
    return start, end


def _to_int(value: Any, lo: int, hi: int) -> int | None:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def _to_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _str_list(value: Any, max_items: int = 10, max_len: int = 80) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:max_items]:
        if isinstance(item, str) and item.strip():
            out.append(item.strip()[:max_len])
    return out


def sanitize_criteria(
    raw: dict[str, Any],
    *,
    today: date,
    countries: list[str],
    departure_cities: list[str],
) -> tuple[TripCriteria, list[str]]:
    """Validate model output. Returns criteria and human-readable warnings."""
    warnings: list[str] = []
    allowed = {c.lower(): c for c in countries}

    picked_countries: list[str] = []
    for name in _str_list(raw.get("countries")):
        canon = normalize_country_name(name)
        match = allowed.get(canon.lower()) or allowed.get(name.lower())
        if match and match not in picked_countries:
            picked_countries.append(match)
        elif not match:
            warnings.append(f"Nie mamy ofert dla kierunku „{name}”, pomijam go.")

    deps_allowed = {_fold(d): d for d in departure_cities}
    picked_deps: list[str] = []
    for name in _str_list(raw.get("departure_cities")):
        folded = _fold(name)[:5]
        matches = [orig for f, orig in deps_allowed.items() if folded and folded in f]
        if matches:
            picked_deps.extend(m for m in matches if m not in picked_deps)
        else:
            warnings.append(f"Brak ofert z wylotem z „{name}”, pomijam to lotnisko.")

    date_from = _to_date(raw.get("date_from"))
    date_to = _to_date(raw.get("date_to"))
    if date_from and date_from < today:
        date_from = today
    if date_to and date_to < today:
        warnings.append("Podany termin jest w przeszłości, pomijam daty.")
        date_from = date_to = None
    if date_from and date_to and date_to < date_from:
        date_from, date_to = date_to, date_from
    if date_from and date_from > today + timedelta(days=550):
        date_from = date_to = None

    dmin = _to_int(raw.get("duration_min"), 1, 30)
    dmax = _to_int(raw.get("duration_max"), 1, 30)
    if dmin and dmax and dmax < dmin:
        dmin, dmax = dmax, dmin

    budget = None
    if raw.get("budget") not in (None, ""):
        try:
            budget = Decimal(str(raw["budget"])).quantize(Decimal("1"))
        except (InvalidOperation, ValueError):
            budget = None
        if budget is not None and not (Decimal(100) <= budget <= Decimal(500000)):
            budget = None
    basis = (
        raw.get("budget_basis")
        if raw.get("budget_basis") in ("per_person", "total")
        else "per_person"
    )

    meals = [m for m in _str_list(raw.get("meal_types")) if m in MEAL_VALUES]

    stars = raw.get("hotel_stars_min")
    try:
        stars = float(stars) if stars not in (None, "") else None
    except (TypeError, ValueError):
        stars = None
    if stars is not None and not (1 <= stars <= 5):
        stars = None
    rating = raw.get("hotel_rating_min")
    try:
        rating = float(rating) if rating not in (None, "") else None
    except (TypeError, ValueError):
        rating = None
    if rating is not None and not (1 <= rating <= 10):
        rating = None

    regions = _str_list(raw.get("regions"))
    # Providers store the Canaries either as country "Wyspy Kanaryjskie" or as
    # Spain + island region. Search them as regions (the region filter also
    # matches the stored country) so both representations are found.
    if "Wyspy Kanaryjskie" in picked_countries or any(
        r.lower() in ("wyspy kanaryjskie", "kanary") for r in regions
    ):
        picked_countries = [c for c in picked_countries if c != "Wyspy Kanaryjskie"]
        regions = [r for r in regions if r.lower() != "kanary"]
        regions += [r for r in ["Wyspy Kanaryjskie", *CANARY_ISLANDS] if r not in regions]

    criteria = TripCriteria(
        countries=picked_countries,
        regions=regions,
        departure_cities=picked_deps,
        date_from=date_from,
        date_to=date_to,
        duration_min=dmin,
        duration_max=dmax,
        budget=budget,
        budget_basis=basis,
        adults=_to_int(raw.get("adults"), 1, 9) or 2,
        children=_to_int(raw.get("children"), 0, 6) or 0,
        meal_types=meals,
        hotel_stars_min=stars,
        hotel_rating_min=rating,
        min_temp_c=_to_int(raw.get("min_temp_c"), 15, 40),
        unsupported_wishes=_str_list(raw.get("unsupported_wishes"), max_items=6, max_len=120),
    )
    return criteria, warnings


# --------------------------------------------------------------------------
# Gemini prompt
# --------------------------------------------------------------------------

CRITERIA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "countries": {"type": "array", "items": {"type": "string"}},
        "regions": {"type": "array", "items": {"type": "string"}},
        "departure_cities": {"type": "array", "items": {"type": "string"}},
        "date_from": {"type": "string", "description": "YYYY-MM-DD"},
        "date_to": {"type": "string", "description": "YYYY-MM-DD"},
        "duration_min": {"type": "integer"},
        "duration_max": {"type": "integer"},
        "budget": {"type": "number"},
        "budget_basis": {"type": "string", "enum": ["per_person", "total"]},
        "adults": {"type": "integer"},
        "children": {"type": "integer"},
        "meal_types": {"type": "array", "items": {"type": "string", "enum": MEAL_VALUES}},
        "hotel_stars_min": {"type": "number"},
        "hotel_rating_min": {"type": "number"},
        "min_temp_c": {"type": "integer"},
        "unsupported_wishes": {"type": "array", "items": {"type": "string"}},
    },
}

CRITERIA_SYSTEM = """Jesteś parserem zapytań w polskiej wyszukiwarce wczasów zorganizowanych.
Zamieniasz życzenie użytkownika na filtry JSON. Nie proponujesz ofert, hoteli ani cen.
Zasady:
- Wypełniaj tylko pola, które wynikają z tekstu. Czego nie ma w tekście, pomiń.
- countries: tylko nazwy z listy dozwolonych krajów, dokładnie w tej pisowni.
- regions: wyspa/region/kurort, jeśli wprost wymieniony (np. Kreta, Majorka, Hurghada).
- Daty: miesiąc bez roku oznacza najbliższe takie przyszłe wystąpienie. "last minute" = od dziś do +21 dni.
- duration w nocach: "tydzień" = 7–8, "dwa tygodnie" = 14–15, "N dni" = N-1 nocy.
- budget w PLN. budget_basis = "total" tylko gdy tekst mówi o kwocie łącznej (razem, w sumie, na wszystkich);
  inaczej "per_person" (w Polsce ceny wycieczek podaje się za osobę).
- adults domyślnie 2, pomiń jeśli nie wiadomo. "sam" = 1. children tylko gdy wymienione dzieci.
- meal_types: all_inclusive, full_board (pełne), half_board (HB, obiadokolacje), bed_and_breakfast (śniadania), self_catering.
  "all inclusive" nie oznacza automatycznie innych wyżywień.
- min_temp_c: "ciepło/słońce" = 24, "gorąco/upał" = 28; pomiń, jeśli nie ma mowy o pogodzie.
- hotel_stars_min z gwiazdek (np. "min 4*"), hotel_rating_min z ocen (skala 0–10, np. "dobrze oceniany" = 8).
- unsupported_wishes: życzenia, których nie da się sprawdzić tymi filtrami (np. "blisko plaży", "aquapark", "cicho"),
  krótko, po polsku.
Zwróć wyłącznie obiekt JSON."""


def build_criteria_prompt(
    query: str, *, today: date, countries: list[str], departure_cities: list[str]
) -> str:
    regions = sorted({r for c in countries for r in DEFAULT_COUNTRY_REGIONS.get(c, [])})
    return (
        f"Dzisiejsza data: {today.isoformat()}\n"
        f"Dozwolone kraje: {', '.join(countries)}\n"
        f"Przykładowe regiony: {', '.join(regions[:80])}\n"
        f"Lotniska wylotu w bazie: {', '.join(departure_cities[:40]) or 'brak danych'}\n"
        f"Wyżywienia: {', '.join(f'{k} ({v})' for k, v in MEAL_LABELS_PL.items() if k != 'unknown')}\n\n"
        f"Zapytanie użytkownika:\n<<<\n{query}\n>>>"
    )


# --------------------------------------------------------------------------
# Rule-based fallback
# --------------------------------------------------------------------------


_NUM = r"(\d+(?:[.,]\d+)?(?:[\s\u00a0]\d{3})*)"


def _amount(num: str, suffix: str | None) -> Decimal | None:
    """Parse "4000", "4 000", "4.000", "4,5" (+ "tys"/"k") into PLN."""
    compact = re.sub(r"[\s\u00a0]", "", num)
    thousands = bool(suffix and _fold(suffix).startswith(("k", "tys")))
    if not thousands and re.fullmatch(r"\d{1,3}([.,]\d{3})+", compact):
        compact = re.sub(r"[.,]", "", compact)  # thousands grouping
    else:
        compact = compact.replace(",", ".")  # decimal fraction
    try:
        value = Decimal(compact)
    except InvalidOperation:
        return None
    return value * 1000 if thousands else value


def parse_with_rules(
    query: str, *, today: date, countries: list[str], departure_cities: list[str]
) -> dict[str, Any]:
    """Deterministic, best-effort parser. Output goes through sanitize_criteria too."""
    text = _fold(query)
    raw: dict[str, Any] = {}

    found_countries: list[str] = []
    for c in countries:
        f = _fold(c)
        stem = f[: max(4, len(f) - 2)]
        if re.search(rf"\b{re.escape(stem)}", text):
            found_countries.append(c)
    for alias, c in COUNTRY_ALIASES.items():
        if re.search(rf"\b{re.escape(_fold(alias))}", text) and c not in found_countries:
            found_countries.append(c)
    if found_countries:
        raw["countries"] = found_countries

    regions = []
    for alias, region in REGION_ALIASES.items():
        if re.search(rf"\b{re.escape(_fold(alias))}", text) and region not in regions:
            regions.append(region)
    if regions:
        raw["regions"] = regions

    deps = []
    for d in departure_cities:
        stem = _fold(d.split()[0])[:5] if d.split() else ""
        if len(stem) >= 4 and re.search(rf"\bz\s+{re.escape(stem)}", text):
            deps.append(d)
    if deps:
        raw["departure_cities"] = deps

    # Budget: "do 4000 zł", "4k", "budżet 5 tys"
    # Prefer amounts with a currency/thousands suffix; a bare number after
    # "do/za/budżet" must not be a duration, head count or star rating.
    m = re.search(rf"{_NUM}\s*(k\b|tys\.?|zl|pln)", text) or re.search(
        rf"(?:do|max|maks\w*|budzet\w*|za)\s*{_NUM}(?![\d.,])(?!\s*(?:noc|dni|dzien|tydz|os|dorosl|dzieci|\*|gwiazd))()",
        text,
    )
    if m:
        value = _amount(m.group(1), m.group(2))
        if value is not None:
            raw["budget"] = value
    raw["budget_basis"] = (
        "total"
        if re.search(r"razem|lacznie|w sumie|za wszystk|na wszystk|calosc", text)
        else "per_person"
    )

    if re.search(r"dwa tygodnie|2 tygodnie", text):
        raw["duration_min"], raw["duration_max"] = 14, 15
    elif re.search(r"tydzien|tygodni", text):
        raw["duration_min"], raw["duration_max"] = 7, 8
    else:
        m = re.search(r"(\d{1,2})\s*(noc|dni|dzien)", text)
        if m:
            n = int(m.group(1)) - (0 if m.group(2) == "noc" else 1)
            raw["duration_min"] = raw["duration_max"] = max(n, 1)
    if re.search(r"weekend|przedluzony weekend", text) and "duration_min" not in raw:
        raw["duration_min"], raw["duration_max"] = 3, 4

    m = re.search(r"(\d)\s*(?:os\b|osob|osoby|dorosl)", text)
    if m:
        raw["adults"] = int(m.group(1))
    elif re.search(r"\bsam\b|\bsama\b|solo", text):
        raw["adults"] = 1
    elif re.search(r"we dwoje|we dwojke|z dziewczyn|z chlopak|z zon|z mezem|para\b", text):
        raw["adults"] = 2
    m = re.search(r"(\d)\s*(?:dzieci|dziecko|dzieckiem)", text)
    if m:
        raw["children"] = int(m.group(1))
    elif re.search(r"z dzieckiem", text):
        raw["children"] = 1

    meals = []
    if re.search(r"all[\s-]?inc|\bai\b|wszystko w cenie", text):
        meals.append("all_inclusive")
    if re.search(r"pelne wyzywienie|\bfb\b", text):
        meals.append("full_board")
    if re.search(r"obiadokolac|\bhb\b|dwa posilki", text):
        meals.append("half_board")
    # "śniadania i obiadokolacje" is half board, not breakfast only.
    breakfast_text = re.sub(r"sniadani\w*\s+i\s+obiadokolac\w*", "", text)
    if re.search(r"sniadani|\bbb\b", breakfast_text):
        meals.append("bed_and_breakfast")
    if re.search(r"bez wyzywienia|wyzywienie wlasne|wlasne wyzywienie|samoobslug|\bro\b", text):
        meals.append("self_catering")
    if meals:
        raw["meal_types"] = meals

    m = re.search(r"(\d)\s*(?:\*|gwiazd)", text)
    if m:
        raw["hotel_stars_min"] = int(m.group(1))
    if re.search(r"dobrze ocenian|dobre opinie|wysoko ocenian|dobra ocen", text):
        raw["hotel_rating_min"] = 8

    if re.search(r"gorac|upal", text):
        raw["min_temp_c"] = 28
    elif re.search(r"ciepl|slonc|slonec|wygrzac", text):
        raw["min_temp_c"] = 24

    if re.search(r"last ?minute|jak najszybciej|najblizsz|zaraz", text):
        raw["date_from"], raw["date_to"] = (
            today.isoformat(),
            (today + timedelta(days=21)).isoformat(),
        )
    else:
        months = [mo for mo, pat in MONTH_PATTERNS.items() if re.search(pat, text)]
        if months:
            # A year, not an amount: "lipiec 2032" yes, "do 2050 zł" / "za 2040" no.
            ym = re.search(
                r"(?<!do )(?<!za )(?<!max )(?<!budzet )\b(20[2-9]\d)\b(?![.,]?\d)"
                r"(?!\s*(?:zl|pln|k\b|tys|/os|na os|od os))",
                text,
            )
            year = int(ym.group(1)) if ym and int(ym.group(1)) >= today.year else None
            ranges = [_month_range(mo, today, year) for mo in months]
            raw["date_from"] = min(r[0] for r in ranges).isoformat()
            raw["date_to"] = max(r[1] for r in ranges).isoformat()

    extras = []
    for pattern, label in (
        (r"plaz", "blisko plaży"),
        (r"aquapark|zjezdzalni", "aquapark"),
        (r"cich|spokoj", "spokojna okolica"),
        (r"zwiedza", "możliwość zwiedzania"),
        (r"nurk|snurk|rafa", "nurkowanie / rafa"),
        (r"imprez|nocne zycie", "życie nocne"),
    ):
        if re.search(pattern, text):
            extras.append(label)
    if extras:
        raw["unsupported_wishes"] = extras
    return raw
