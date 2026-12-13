"""Weather, sea and safety risks for a destination and travel dates.

Seasonal risks are a curated table of well-known patterns (khamsin in Egypt, jellyfish in
the Mediterranean in high summer, hurricane season in the Caribbean, monsoons). They say
"this can happen in this season", never "this will happen". Heat comes from the approximate
climate table (app.planner.climate) and the user's heat tolerance.

MSZ: gov.pl renders travel warnings with JavaScript and has no API, so the app can't read
them. It links to the official page and shows the level Adrian saved for the country
(RiskNotes), with the date he checked it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.enrichment.locations import fold
from app.planner.climate import max_temp, months_between
from app.trips.store import RiskNotes

MSZ_URL = "https://www.gov.pl/web/dyplomacja/informacje-dla-podrozujacych"
ODYSEUSZ_URL = "https://odyseusz.msz.gov.pl"

MSZ_LEVELS = {
    1: "Zachowaj zwykłą ostrożność",
    2: "Zachowaj szczególną ostrożność",
    3: "MSZ odradza podróże, które nie są konieczne",
    4: "MSZ odradza wszelkie podróże",
}


@dataclass(frozen=True)
class SeasonalRisk:
    code: str
    countries: tuple[str, ...]  # folded country names
    months: tuple[int, ...]
    severity: int  # 1 low, 2 medium, 3 high
    title: str
    detail: str
    regions: tuple[str, ...] = ()  # folded region fragments; empty = whole country
    peak: tuple[int, ...] = ()  # months where severity is +1


MED_JELLY = ("hiszpania", "wlochy", "grecja", "turcja", "cypr", "malta", "tunezja", "chorwacja", "czarnogora", "albania")

SEASONAL: list[SeasonalRisk] = [
    SeasonalRisk(
        "khamsin", ("egipt",), (2, 3, 4, 5, 6), 1,
        "Khamsin: gorący wiatr z pustyni",
        "Wiosną zdarzają się dni z gorącym, suchym wiatrem i pyłem z Sahary (zwykle 1–3 dni). "
        "Nad Morzem Czerwonym bywa wtedy mglisto od piasku, a wycieczki na morze są odwoływane.",
        peak=(3, 4),
    ),
    SeasonalRisk(
        "winter_wind", ("egipt",), (12, 1, 2), 1,
        "Zimą wieje i wieczory są chłodne",
        "Od grudnia do lutego nad Morzem Czerwonym często mocno wieje, a woda ma ok. 21–23°C. "
        "Na leżak w słońcu jest ciepło, wieczorem przyda się bluza.",
    ),
    SeasonalRisk(
        "jellyfish", MED_JELLY, (6, 7, 8, 9), 1,
        "Możliwe meduzy",
        "W szczycie lata w Morzu Śródziemnym pojawiają się meduzy (np. bełtwa świecąca). "
        "Zwykle przez kilka dni, nie cały sezon. Sprawdzaj flagi i tablice na plaży.",
        peak=(7, 8),
    ),
    SeasonalRisk(
        "jellyfish_black_sea", ("bulgaria",), (7, 8, 9), 1,
        "Meduzy w Morzu Czarnym",
        "Pod koniec lata bywa sporo meduz (głównie chełbia modra, niegroźna, ale nieprzyjemna).",
    ),
    SeasonalRisk(
        "wildfires", ("grecja", "turcja", "cypr", "hiszpania", "chorwacja", "albania"), (7, 8, 9), 1,
        "Sezon pożarów lasów",
        "W upalne, wietrzne dni zdarzają się pożary w pobliżu kurortów. Zapisz się w Odyseuszu i śledź komunikaty lokalne.",
        peak=(7, 8),
    ),
    SeasonalRisk(
        "hurricanes", ("dominikana", "meksyk", "kuba"), (6, 7, 8, 9, 10, 11), 2,
        "Sezon huraganów",
        "Na Karaibach od czerwca do listopada (szczyt sierpień–październik) mogą przejść huragany i ulewy.",
        peak=(8, 9, 10),
    ),
    SeasonalRisk(
        "sargassum", ("meksyk", "dominikana"), (4, 5, 6, 7, 8, 9), 1,
        "Sargassum (glony na plażach)",
        "Od wiosny do jesieni na plaże Karaibów wyrzucane są brunatne glony. Część hoteli codziennie je sprząta.",
        peak=(6, 7, 8),
    ),
    SeasonalRisk(
        "monsoon", ("malediwy", "sri lanka", "tajlandia"), (5, 6, 7, 8, 9, 10), 2,
        "Pora deszczowa",
        "Monsun: krótkie, ale mocne ulewy i wyższe fale. Ceny są wtedy niższe nie bez powodu.",
    ),
    SeasonalRisk(
        "long_rains", ("tanzania", "kenia"), (4, 5), 2,
        "Pora deszczowa",
        "Kwiecień i maj to „długie deszcze” na Zanzibarze i w Kenii. Część hoteli jest wtedy zamknięta.",
    ),
    SeasonalRisk(
        "calima", ("hiszpania", "wyspy kanaryjskie"), (1, 2, 3, 12), 1,
        "Calima (pył z Sahary)",
        "Na Wyspach Kanaryjskich zimą zdarza się calima: mgła pyłowa i gorsza jakość powietrza przez 1–3 dni.",
        regions=("teneryfa", "gran canaria", "lanzarote", "fuerteventura", "kanaryjsk", "la palma"),
    ),
]

SEVERITY_LABEL = {1: "niskie", 2: "średnie", 3: "wysokie"}

# heat thresholds by tolerance (°C, approximate average daily max)
HEAT_LIMITS = {"low": (30, 33), "medium": (33, 36), "high": (36, 39)}


def _country_key(country: str, region: str | None) -> set[str]:
    keys = {fold(country)}
    if region and any(k in fold(region) for k in ("kanaryjsk", "teneryfa", "gran canaria", "lanzarote", "fuerteventura")):
        keys.add("wyspy kanaryjskie")
        keys.add("hiszpania")
    return keys


def seasonal_risks(country: str, region: str | None, start: date, end: date) -> list[dict]:
    months = months_between(start, end)
    keys = _country_key(country, region)
    region_f = fold(region)
    out = []
    for r in SEASONAL:
        if not keys & set(r.countries):
            continue
        if r.regions and not any(x in region_f for x in r.regions):
            continue
        hit = [m for m in months if m in r.months]
        if not hit:
            continue
        sev = min(3, r.severity + (1 if any(m in r.peak for m in hit) else 0))
        out.append(
            {
                "code": r.code,
                "kind": "season",
                "severity": sev,
                "severity_label": SEVERITY_LABEL[sev],
                "title": r.title,
                "detail": r.detail,
            }
        )
    return out


def heat_risk(country: str, region: str | None, start: date, end: date, tolerance: str = "medium") -> dict | None:
    temps = [t for m in months_between(start, end) if (t := max_temp(country, region, m)) is not None]
    if not temps:
        return None
    hottest = max(temps)
    warn, high = HEAT_LIMITS.get(tolerance, HEAT_LIMITS["medium"])
    if hottest < warn:
        return None
    sev = 3 if hottest >= high else 2
    return {
        "code": "heat",
        "kind": "heat",
        "severity": sev,
        "severity_label": SEVERITY_LABEL[sev],
        "title": f"Upał: średnio ok. {hottest}°C w dzień",
        "detail": (
            "To średnia z wielu lat, w pojedyncze dni bywa cieplej. "
            + ("Przy Twojej tolerancji upału to może być za dużo. " if sev == 3 else "")
            + "Szukaj hotelu z cieniem przy basenie i klimatyzacją."
        ),
        "approx_max_temp_c": hottest,
    }


def msz_status(country: str, notes: RiskNotes, today: date | None = None) -> dict:
    today = today or date.today()
    note = notes.for_country(country)
    base = {"url": MSZ_URL, "odyseusz_url": ODYSEUSZ_URL}
    if not note:
        return {
            **base,
            "level": None,
            "label": "Sprawdź komunikat MSZ przed zakupem",
            "detail": "Aplikacja nie odczyta ostrzeżeń MSZ automatycznie. Możesz zapisać poziom, który przeczytasz.",
            "stale": True,
        }
    age = (today - note.checked_on).days
    return {
        **base,
        "level": note.level,
        "label": MSZ_LEVELS[note.level],
        "detail": note.note,
        "checked_on": note.checked_on.isoformat(),
        "stale": age > 30,
    }


def assess(
    country: str,
    region: str | None,
    start: date,
    end: date,
    *,
    notes: RiskNotes,
    tolerance: str = "medium",
    today: date | None = None,
) -> dict:
    items = seasonal_risks(country, region, start, end)
    heat = heat_risk(country, region, start, end, tolerance)
    if heat:
        items.append(heat)
    msz = msz_status(country, notes, today)
    if msz["level"] and msz["level"] >= 3:
        items.append(
            {
                "code": "msz",
                "kind": "safety",
                "severity": 3,
                "severity_label": "wysokie",
                "title": msz["label"],
                "detail": msz.get("detail") or "Sprawdź, czy dotyczy regionu, do którego jedziesz.",
            }
        )
    items.sort(key=lambda x: -x["severity"])
    worst = max((i["severity"] for i in items), default=0)
    return {"country": country, "region": region, "items": items, "worst": worst, "msz": msz}


def risk_penalty(assessment: dict) -> float:
    """Points to subtract when ranking trips (0..30)."""
    pen = 0.0
    for i in assessment["items"]:
        pen += {1: 2, 2: 6, 3: 12}[i["severity"]]
    if (assessment["msz"].get("level") or 0) >= 4:
        pen += 30
    return min(pen, 30.0)
