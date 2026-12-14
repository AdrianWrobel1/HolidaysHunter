"""Explanations for the selected offers.

Gemini receives only facts computed by the selector and writes short Polish
text. ``numbers_are_grounded`` rejects any text that mentions an amount not
present in those facts, so the model cannot introduce a price. The template
explanation is used without an API key, on errors, or on rejection.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from decimal import Decimal
from typing import Any

from app.planner.gemini import GeminiError, generate_json
from app.planner.schemas import MEAL_LABELS_PL, TripCriteria
from app.planner.selector import Ranked, Selection

logger = logging.getLogger(__name__)

PROVIDER_LABELS = {"itaka": "Itaka", "tui": "TUI", "rainbow": "Rainbow", "wakacje_pl": "Wakacje.pl", "exim": "Exim Tours", "grecos": "Grecos", "anex": "Anex Tour"}


def fmt_pln(value: Decimal | float | int) -> str:
    return f"{int(round(float(value))):,}".replace(",", " ") + " zł"


def _fmt_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def offer_facts(ref: str, r: Ranked, history: tuple[Decimal, Decimal] | None) -> dict[str, Any]:
    o = r.offer
    facts: dict[str, Any] = {
        "ref": ref,
        "biuro": PROVIDER_LABELS.get(o.provider, o.provider),
        "hotel": o.hotel_name,
        "kraj": o.country,
        "region": o.region,
        "miasto": o.city,
        "gwiazdki": float(o.hotel_stars) if o.hotel_stars is not None else None,
        "ocena_0_10": float(o.hotel_rating) if o.hotel_rating is not None else None,
        "wylot": o.departure_date.isoformat(),
        "powrot": o.return_date.isoformat(),
        "noce": o.duration_nights,
        "lotnisko": o.departure_city,
        "wyzywienie": MEAL_LABELS_PL.get(o.meal_type, o.meal_type),
        "cena_za_osobe_pln": int(round(float(o.price_per_person))),
        "cena_dla_grupy_pln": int(r.group_price),
        "cena_za_noc_za_osobe_pln": int(
            round(float(o.price_per_person) / max(o.duration_nights, 1))
        ),
        "mediana_podobnych_za_noc_pln": int(r.median_ppn) if r.median_ppn is not None else None,
        "taniej_niz_mediana_proc": r.deal_pct,
        "liczba_podobnych_ofert": r.comparable_count,
        "ponad_budzet": r.over_budget,
        "orientacyjna_temp_max_c": r.approx_temp,
        "wynik_0_100": r.score,
    }
    if history:
        first, low = history
        facts["pierwsza_widziana_cena_za_osobe_pln"] = int(round(float(first)))
        facts["najnizsza_widziana_cena_za_osobe_pln"] = int(round(float(low)))
    return facts


def template_why(r: Ranked, history: tuple[Decimal, Decimal] | None) -> tuple[str, str]:
    o = r.offer
    parts = [
        f"{fmt_pln(o.price_per_person)}/os. za {o.duration_nights} nocy "
        f"({MEAL_LABELS_PL.get(o.meal_type, o.meal_type)}), wylot {_fmt_date(o.departure_date)} "
        f"z {o.departure_city}."
    ]
    if r.deal_pct is not None:
        if r.deal_pct >= 1:
            parts.append(
                f"Za noc o {r.deal_pct:.0f}% taniej niż mediana {r.comparable_count} podobnych ofert "
                f"({r.comparable_basis})."
            )
        elif r.deal_pct <= -1:
            parts.append(
                f"Za noc o {abs(r.deal_pct):.0f}% drożej niż mediana {r.comparable_count} podobnych ofert."
            )
        else:
            parts.append("Cena za noc na poziomie mediany podobnych ofert.")
    if o.hotel_rating is not None:
        parts.append(f"Ocena hotelu {float(o.hotel_rating):.1f}/10.")
    if r.approx_temp is not None:
        parts.append(f"Orientacyjnie ok. {r.approx_temp}°C w dzień.")
    if history:
        first, low = history
        if Decimal(o.price_per_person) < first:
            parts.append(f"Potaniała od pierwszej widzianej ceny {fmt_pln(first)}.")
    warn = []
    if r.over_budget:
        warn.append("Ponad Twój budżet.")
    if o.hotel_rating is None:
        warn.append("Brak oceny hotelu.")
    if o.meal_type == "unknown":
        warn.append("Biuro nie podaje wyżywienia.")
    if r.deal_pct is None:
        warn.append("Za mało podobnych ofert, by ocenić, czy to okazja.")
    return " ".join(parts), " ".join(warn)


def template_summary(sel: Selection) -> str:
    if not sel.ranked:
        return "Nie znalazłem ofert spełniających te warunki, nawet po poluzowaniu kryteriów."
    best = sel.ranked[0]
    return (
        f"Przejrzałem {sel.candidates_count} pasujących ofert i wybrałem {len(sel.ranked)}. "
        f"Najwyżej oceniona to {best.offer.hotel_name} ({best.offer.country}) za "
        f"{fmt_pln(best.offer.price_per_person)}/os."
    )


EXPLAIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "offers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string"},
                    "why": {"type": "string"},
                    "watch_out": {"type": "string"},
                },
                "required": ["ref", "why"],
            },
        },
    },
    "required": ["summary", "offers"],
}

EXPLAIN_SYSTEM = """Jesteś doradcą w polskiej wyszukiwarce wczasów. Dostajesz życzenie użytkownika i listę
ofert wybranych przez algorytm, z policzonymi faktami. Napisz po polsku, zwięźle i konkretnie:
- summary: 2–3 zdania, co wybrano i dlaczego, z uwzględnieniem poluzowanych kryteriów.
- dla każdej oferty (po ref): why — 1–2 zdania, dlaczego pasuje do życzenia; watch_out — krótko, na co uważać
  (pusty tekst, jeśli nic).
Twarde zasady:
- Używaj WYŁĄCZNIE liczb z faktów (ceny, procenty, oceny, daty). Nie licz nowych kwot, nie zaokrąglaj inaczej.
- Nie dodawaj informacji o hotelu, plaży, atrakcjach ani pogodzie, których nie ma w faktach.
- Jeśli życzenie zawiera rzeczy, których nie da się sprawdzić (lista "niesprawdzalne"), napisz w summary,
  że trzeba je sprawdzić na stronie biura.
- Temperatura to orientacyjna średnia, nie prognoza.
Zwróć wyłącznie obiekt JSON."""


# A number: digits, optional space-grouped thousands ("2 100"), then optional
# "."/"," groups ("9.999,00", "8,5", "15.03.2031"). Separators must sit between
# digits, so "7, 2100" is two numbers, not 7.21.
_NUMBER_RE = re.compile(r"\d+(?:[\s\u00a0]\d{3}(?!\d))*(?:[.,]\d+)*")


def _numbers(text: str) -> list[float]:
    """Numbers in ``text``. Unparseable tokens yield inf, so the guard fails closed."""
    out: list[float] = []
    for match in _NUMBER_RE.finditer(text):
        before = len(out)
        _parse_token(match.group(0), out)
        # "9,9 tys. zł" / "10k" / "1,2 mln": scale, so the small-number exemption can't hide it.
        suffix = _MULTIPLIER_RE.match(text, match.end())
        if suffix:
            factor = 1_000_000 if suffix.group(1).lower().startswith("mln") else 1000
            out[before:] = [n * factor for n in out[before:]]
    return out


_MULTIPLIER_RE = re.compile(r"[\s\u00a0]*(tys|k\b|mln)", re.I)


def _parse_token(raw: str, out: list[float]) -> None:
    token = re.sub(r"[\s\u00a0]", "", raw)
    try:
        if "." in token and "," in token:
            # Mixed: the last separator is the decimal one ("9.999,00", "9,999.00").
            dec = "," if token.rfind(",") > token.rfind(".") else "."
            other = "." if dec == "," else ","
            parts = token.split(dec)
            if len(parts) != 2 or not re.fullmatch(r"\d{1,3}(\%s\d{3})*" % other, parts[0]):
                raise ValueError(token)
            out.append(float(parts[0].replace(other, "") + "." + parts[1]))
        elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", token):
            out.append(float(re.sub(r"[.,]", "", token)))  # "3.500" = thousands
        elif token.count(".") + token.count(",") <= 1:
            out.append(float(token.replace(",", ".")))  # "8,5", "2100"
        else:
            # Dates like "15.03.2031": check each part on its own.
            out.extend(float(p) for p in re.split(r"[.,]", token))
    except ValueError:
        out.append(float("inf"))


def _collect_numbers(obj: Any, acc: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, int | float | Decimal):
        f = float(obj)
        acc.update({f, float(round(f)), abs(f), float(round(abs(f)))})
    elif isinstance(obj, str):
        acc.update(_numbers(obj))
        for n in _numbers(obj):
            acc.add(float(round(n)))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, acc)
    elif isinstance(obj, list | tuple):
        for v in obj:
            _collect_numbers(v, acc)


def numbers_are_grounded(text: str, allowed: set[float]) -> bool:
    """Every number >= 31 in ``text`` must appear in the facts (±1 for rounding).

    Small numbers (nights, days, stars, ratings, temperatures, list counts) are
    allowed freely; amounts and percentages above 30 must come from the facts.
    """
    for n in _numbers(text):
        if n < 31:
            continue
        if not any(abs(n - a) <= 1 for a in allowed):
            return False
    return True


async def explain(
    query: str, criteria: TripCriteria, sel: Selection, refs: list[str], *, use_gemini: bool
) -> tuple[str, dict[str, tuple[str, str]], str]:
    """Return (summary, {ref: (why, watch_out)}, source)."""
    templates = {
        ref: template_why(r, sel.history.get(r.offer.id))
        for ref, r in zip(refs, sel.ranked, strict=True)
    }
    fallback = (template_summary(sel), templates, "rules")
    if not use_gemini or not sel.ranked:
        return fallback

    facts = [
        offer_facts(ref, r, sel.history.get(r.offer.id))
        for ref, r in zip(refs, sel.ranked, strict=True)
    ]
    context = {
        "zyczenie": query,
        "kryteria": criteria.model_dump(mode="json", exclude={"unsupported_wishes"}),
        "niesprawdzalne": criteria.unsupported_wishes,
        "poluzowano": sel.relaxations,
        "liczba_przejrzanych_ofert": sel.candidates_count,
        "oferty": facts,
    }
    try:
        data = await generate_json(
            system=EXPLAIN_SYSTEM,
            prompt=json.dumps(context, ensure_ascii=False, default=str),
            schema=EXPLAIN_SCHEMA,
            temperature=0.4,
        )
    except GeminiError as exc:
        logger.warning("Planner explanation via Gemini failed: %s", exc)
        return fallback

    # Only numbers computed for the selected offers count as facts: the user's
    # query and budget must not make a wrong amount look verified.
    allowed: set[float] = set()
    _collect_numbers(facts, allowed)
    allowed.add(float(sel.candidates_count))
    for r in sel.ranked:
        allowed.update({float(r.offer.departure_date.year), float(r.offer.return_date.year)})

    per_offer_allowed: dict[str, set[float]] = {}
    for f, r in zip(facts, sel.ranked, strict=True):
        own: set[float] = {float(r.offer.departure_date.year), float(r.offer.return_date.year)}
        _collect_numbers(f, own)
        per_offer_allowed[f["ref"]] = own

    summary = data.get("summary") if isinstance(data.get("summary"), str) else ""
    if not summary.strip() or not numbers_are_grounded(summary, allowed):
        summary = template_summary(sel)
        source_ok = False
    else:
        source_ok = True

    result = dict(templates)
    items = data.get("offers") if isinstance(data.get("offers"), list) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        ref = item.get("ref")
        why = item.get("why") if isinstance(item.get("why"), str) else ""
        watch = item.get("watch_out") if isinstance(item.get("watch_out"), str) else ""
        if ref not in result or not why.strip():
            continue
        # Each offer's text is checked against its own facts only, so a price of
        # one offer can't be attributed to another.
        own = per_offer_allowed[ref]
        if numbers_are_grounded(why, own) and numbers_are_grounded(watch, own):
            # Keep our own warnings (over budget etc.) next to the model's text.
            own_warn = templates[ref][1]
            merged_warn = " ".join(x for x in (watch.strip(), own_warn) if x)
            result[ref] = (why.strip()[:600], merged_warn[:600])
        else:
            logger.warning("Planner: rejected Gemini text for %s (ungrounded number)", ref)
    return summary.strip()[:1200], result, "gemini" if source_ok else "rules"
