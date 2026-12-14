"""Search by a sentence: "Grecja w lipcu do 8 tys., 2+1, all inclusive, blisko plaży".

The sentence becomes the search page's own URL filters, so the user sees and can edit
every filter afterwards. Gemini parses when GEMINI_API_KEY is set; otherwise (or when it
fails) deterministic rules do. Either way the output goes through the planner's
``sanitize_criteria`` plus the hotel-filter checks below, so a model mistake can only
narrow or widen the search, never inject values the search doesn't know.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.hotels.features import FEATURE_LABELS, KIDS_FEATURES
from app.models.offer import Offer
from app.planner.criteria import (
    CRITERIA_SCHEMA,
    CRITERIA_SYSTEM,
    _fold,
    build_criteria_prompt,
    known_countries,
    parse_with_rules,
    sanitize_criteria,
)
from app.planner.gemini import GeminiError, gemini_enabled, generate_json
from app.planner.schemas import MEAL_LABELS_PL

logger = logging.getLogger(__name__)

NEAR_BEACH_M = 500
AT_BEACH_M = 200
SHORT_TRANSFER_MIN = 60
TAGGABLE = [*KIDS_FEATURES, "dla_rodzin", "dla_doroslych", "piaszczysta_plaza"]


class NlSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=400)


class NlChip(BaseModel):
    key: str  # URL key it sets (kraj, cena_do, ...)
    label: str


class NlSearchResponse(BaseModel):
    query: str
    source: str  # gemini | rules
    # URL filters of the search page (lib/searchParams.ts keys); lists for repeated keys
    filters: dict[str, Any]
    chips: list[NlChip]
    # budget read as per person; the UI offers switching to "za wszystkich"
    budget_basis: str | None = None
    not_understood: list[str] = []
    warnings: list[str] = []


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        **CRITERIA_SCHEMA["properties"],
        "beach_max_m": {"type": "integer"},
        "transfer_max_min": {"type": "integer"},
        "hotel_tags": {"type": "array", "items": {"type": "string", "enum": TAGGABLE}},
    },
}

SYSTEM = (
    CRITERIA_SYSTEM.replace(
        '- unsupported_wishes: życzenia, których nie da się sprawdzić tymi filtrami (np. "blisko plaży", "aquapark", "cicho"),\n  krótko, po polsku.',
        "- beach_max_m: odległość hotelu od plaży w metrach. \"blisko plaży\" = 500, \"przy plaży\", \"pierwsza linia\" = 200,\n"
        "  \"do plaży max X m\" = X. Pomiń, jeśli nie ma mowy o plaży.\n"
        "- transfer_max_min: maksymalny dojazd z lotniska w minutach. \"krótki transfer\", \"blisko lotniska\" = 60.\n"
        f"- hotel_tags: tylko z listy {', '.join(TAGGABLE)}. aquapark = aquapark/park wodny,"
        " zjezdzalnie = zjeżdżalnie, brodzik = brodzik albo basen dla dzieci, animacje_dzieci = animacje dla dzieci,"
        " miniclub = mini klub, plac_zabaw = plac zabaw, dla_rodzin = hotel rodzinny, dla_doroslych = tylko dla dorosłych.\n"
        "- unsupported_wishes: życzenia, których nie da się sprawdzić tymi filtrami (np. \"cicho\", \"blisko centrum\"),\n"
        "  krótko, po polsku.",
    )
    + "\nZapis \"2+1\" oznacza 2 dorosłych i 1 dziecko, \"2+2\" 2 dorosłych i 2 dzieci."
    + "\n\"8 tys.\" = 8000. Bez słów \"na osobę\"/\"za osobę\" ani \"razem\" przyjmij per_person."
)


def _rules_extras(query: str) -> dict[str, Any]:
    """What parse_with_rules doesn't cover: 2+1, thousands, beach, transfer, facilities."""
    text = _fold(query)
    raw: dict[str, Any] = {}
    m = re.search(r"\b([1-6])\s*\+\s*([0-4])\b", text)
    if m:
        raw["adults"], raw["children"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"(?:do|max|maks\w*|budzet\w*|za)?\s*(\d+(?:[.,]\d+)?)\s*(?:tys|tysiec|tysiecy|k)\b\.?", text)
    if m:
        raw["budget"] = Decimal(m.group(1).replace(",", ".")) * 1000

    m = re.search(r"(?:plaz\w*[^,.;\d]{0,20}(\d{2,4})\s*m\b)|(?:(\d{2,4})\s*m\w*\s*(?:od|do)\s+(?:[a-z]+\s+){0,2}?plaz)", text)
    if m:
        raw["beach_max_m"] = int(m.group(1) or m.group(2))
    elif re.search(r"(tuz |bezposrednio )?przy plaz|pierwsz\w* lini|nad sam\w* (morz|plaz)", text):
        raw["beach_max_m"] = AT_BEACH_M
    elif re.search(r"(blisko|niedaleko|kolo|obok|blizej)\s+(do\s+)?(plaz|morz)|plaz\w* blisko", text):
        raw["beach_max_m"] = NEAR_BEACH_M

    m = re.search(r"transfer\w*[^,.;\d]{0,20}(\d{1,3})\s*(min|h|godz)", text)
    if m:
        n = int(m.group(1))
        raw["transfer_max_min"] = n * 60 if m.group(2) != "min" else n
    elif re.search(r"krotk\w* transfer|blisko lotnisk|szybki transfer|krotk\w* dojazd", text):
        raw["transfer_max_min"] = SHORT_TRANSFER_MIN

    tags = []
    for pattern, tag in (
        (r"aqua ?park|park wodny|water ?park", "aquapark"),
        (r"zjezdzal", "zjezdzalnie"),
        (r"brodzik|basen\w* dla dzieci|basen\w* dzieciec", "brodzik"),
        (r"animac", "animacje_dzieci"),
        (r"mini ?(club|klub)|miniclub|klub\w* dla dzieci|kids ?club", "miniclub"),
        (r"plac\w* zabaw", "plac_zabaw"),
        (r"piaszczyst", "piaszczysta_plaza"),
        (r"tylko dla dorosl|adults only|bez dzieci", "dla_doroslych"),
        (r"rodzinn", "dla_rodzin"),
    ):
        if re.search(pattern, text):
            tags.append(tag)
    if tags:
        raw["hotel_tags"] = tags
    return raw


# Distances and times the planner's budget rule would read as money ("plaża do 500 m").
# Only spans tied to a beach/transfer word: "do 4000 minimum 4*" keeps its budget.
_NOT_MONEY = [
    re.compile(
        r"(plaz\w*|morz\w*|transfer\w*|dojazd\w*|lotnisk\w*)([^,.;\d]{0,25})"
        r"\d+(?:[.,]\d+)?\s*(?:km|m|metr\w*|min|minut\w*|h|godz\w*)\b"
    ),
    re.compile(
        r"\d+(?:[.,]\d+)?\s*(?:km|m|metr\w*|min|minut\w*|h|godz\w*)\s+(?:od|do)\s+(?:[a-z]+\s+){0,2}?"
        r"(plaz\w*|morz\w*|lotnisk\w*)"
    ),
]


def _strip_distances(text: str) -> str:
    text = _NOT_MONEY[0].sub(lambda m: f"{m.group(1)}{m.group(2)}", text)
    return _NOT_MONEY[1].sub(lambda m: m.group(1), text)


def parse_rules(query: str, *, today: date, countries: list[str], departure_cities: list[str]) -> dict:
    money_text = _strip_distances(_fold(query))
    raw = parse_with_rules(money_text, today=today, countries=countries, departure_cities=departure_cities)
    extras = _rules_extras(query)
    if "budget" in extras and "budget" in raw and raw["budget"] < 1000 <= extras["budget"]:
        raw["budget"] = extras["budget"]  # "8 tys." read as 8 by the planner's rules
    for k, v in extras.items():
        if k == "budget":
            raw.setdefault("budget", v)
        else:
            raw[k] = v
    if extras:
        # these are filters now, not unsupported wishes
        raw["unsupported_wishes"] = [
            w for w in raw.get("unsupported_wishes", [])
            if w not in ("blisko plaży", "aquapark")
        ]
    return raw


def _int_in(value: Any, lo: int, hi: int) -> int | None:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def _fmt_pln(v: Decimal) -> str:
    return f"{int(v):,}".replace(",", " ") + " zł"


def _beach_label(m: int) -> str:
    return "przy plaży (do 200 m)" if m <= AT_BEACH_M else f"plaża do {m} m"


def to_filters(raw: dict[str, Any], *, today: date, countries: list[str], departure_cities: list[str]):
    crit, warnings = sanitize_criteria(raw, today=today, countries=countries, departure_cities=departure_cities)
    f: dict[str, Any] = {}
    chips: list[NlChip] = []

    if crit.countries:
        f["kraj"] = crit.countries
        chips.append(NlChip(key="kraj", label=", ".join(crit.countries)))
    if crit.regions:
        f["region"] = crit.regions
        chips.append(NlChip(key="region", label=", ".join(crit.regions[:4])))
    if crit.departure_cities:
        f["wylot"] = crit.departure_cities
        chips.append(NlChip(key="wylot", label="wylot: " + ", ".join(crit.departure_cities[:3])))
    if crit.date_from:
        f["od"] = crit.date_from.isoformat()
    if crit.date_to:
        f["do"] = crit.date_to.isoformat()
    if crit.date_from or crit.date_to:
        label = " – ".join(d.strftime("%d.%m.%Y") for d in (crit.date_from, crit.date_to) if d)
        chips.append(NlChip(key="od", label=f"termin {label}"))
    if crit.duration_min:
        f["noce_od"] = crit.duration_min
    if crit.duration_max:
        f["noce_do"] = crit.duration_max
    if crit.duration_min or crit.duration_max:
        a, b = crit.duration_min, crit.duration_max
        chips.append(NlChip(key="noce_od", label=f"{a}–{b} nocy" if a and b and a != b else f"{a or b} nocy"))

    explicit_party = "adults" in raw or "children" in raw
    if explicit_party:
        f["dorosli"] = crit.adults
        f["dzieci"] = crit.children
        chips.append(NlChip(key="dorosli", label=f"{crit.adults}+{crit.children}" if crit.children else f"{crit.adults} dorosłych"))

    basis = None
    if crit.budget:
        basis = crit.budget_basis
        if basis == "total":
            f["cena_calosc_do"] = int(crit.budget)
            chips.append(NlChip(key="cena_calosc_do", label=f"do {_fmt_pln(crit.budget)} za wszystkich"))
        else:
            f["cena_do"] = int(crit.budget)
            chips.append(NlChip(key="cena_do", label=f"do {_fmt_pln(crit.budget)}/os."))
    if crit.meal_types:
        f["wyzywienie"] = crit.meal_types
        chips.append(NlChip(key="wyzywienie", label=", ".join(MEAL_LABELS_PL.get(m, m) for m in crit.meal_types)))
    if crit.hotel_stars_min:
        f["gwiazdki"] = crit.hotel_stars_min
        chips.append(NlChip(key="gwiazdki", label=f"min. {crit.hotel_stars_min:g}*"))
    if crit.hotel_rating_min:
        f["ocena_od"] = crit.hotel_rating_min
        chips.append(NlChip(key="ocena_od", label=f"ocena od {crit.hotel_rating_min:g}"))

    beach = _int_in(raw.get("beach_max_m"), 50, 5000)
    if beach:
        f["plaza_do"] = beach
        chips.append(NlChip(key="plaza_do", label=_beach_label(beach)))
    transfer = _int_in(raw.get("transfer_max_min"), 10, 300)
    if transfer:
        f["transfer_do"] = transfer
        chips.append(NlChip(key="transfer_do", label=f"transfer do {transfer} min"))
    tags = [t for t in dict.fromkeys(raw.get("hotel_tags") or []) if t in TAGGABLE]
    if tags:
        f["hotel"] = tags
        chips.append(NlChip(key="hotel", label=", ".join(FEATURE_LABELS[t].lower() for t in tags)))

    not_understood = list(crit.unsupported_wishes)
    if crit.min_temp_c:
        not_understood.append(f"pogoda min. {crit.min_temp_c}°C (ustaw w profilu)")
    return f, chips, basis, not_understood, warnings


async def _distinct(session: AsyncSession, column) -> list[str]:
    from sqlalchemy import select

    rows = await session.execute(
        select(column).distinct().where(Offer.is_available.is_(True), column.is_not(None))
    )
    return sorted(v for (v,) in rows.all() if v)


async def parse_search(session: AsyncSession, query: str, *, today: date | None = None) -> NlSearchResponse:
    today = today or date.today()
    countries = known_countries(await _distinct(session, Offer.country))
    departure_cities = await _distinct(session, Offer.departure_city)
    warnings: list[str] = []
    source = "rules"
    raw = None
    if gemini_enabled():
        try:
            raw = await generate_json(
                system=SYSTEM,
                prompt=build_criteria_prompt(query, today=today, countries=countries, departure_cities=departure_cities),
                schema=SCHEMA,
                temperature=0.0,
            )
            source = "gemini"
        except GeminiError as exc:
            logger.warning("NL search: Gemini failed, using rules: %s", exc)
            warnings.append("Gemini nie odpowiedział, zdanie zrozumiałem prostymi regułami.")
    if raw is None:
        raw = parse_rules(query, today=today, countries=countries, departure_cities=departure_cities)
    filters, chips, basis, not_understood, crit_warnings = to_filters(
        raw, today=today, countries=countries, departure_cities=departure_cities
    )
    if not filters:
        warnings.append("Nie rozpoznałem żadnego filtra. Spróbuj np. „Grecja w lipcu do 4 tys., all inclusive”.")
    return NlSearchResponse(
        query=query, source=source, filters=filters, chips=chips, budget_basis=basis,
        not_understood=not_understood, warnings=[*warnings, *crit_warnings],
    )
