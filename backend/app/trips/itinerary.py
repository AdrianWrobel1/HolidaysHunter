"""Trip plan for one chosen offer: day-by-day plan, optional excursions, packing list.

With GEMINI_API_KEY the plan is written by Gemini from facts the app gives it (hotel,
place, dates, flight times, board, party, approximate climate, seasonal risks). Gemini is
told not to invent prices or hotel facts; any price-like number in its answer is dropped.
Without a key (or when Gemini fails) the plan comes from rules below: still useful, just
less tailored. Results are cached per offer and inputs, so a plan costs one call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.enrichment.locations import fold
from app.models.offer import Offer
from app.planner.climate import max_temp
from app.planner.gemini import GeminiError, gemini_enabled, generate_json
from app.planner.schemas import MEAL_LABELS_PL
from app.trips.risk import seasonal_risks
from app.trips.store import ITINERARY_CACHE_KEY, load_json, save_json

logger = logging.getLogger(__name__)
CACHE_MAX = 40


class ItineraryRequest(BaseModel):
    pace: Literal["relaks", "zrownowazony", "aktywny"] = "zrownowazony"
    interests: list[str] = Field(default_factory=list, max_length=8)
    child_ages: list[int] = Field(default_factory=list, max_length=8)
    refresh: bool = False


# --- popular excursions (what resort reps usually sell), by folded region/country -----------------

EXCURSIONS: list[tuple[str, list[tuple[str, str]]]] = [
    ("hurghada", [("Rejs na wyspę Giftun ze snorkelingiem", "rafa koralowa i biała plaża"),
                  ("Luksor: Dolina Królów i Karnak (cały dzień)", "najważniejsze zabytki Egiptu"),
                  ("Quady i wioska beduińska o zachodzie słońca", "pustynia blisko hotelu")]),
    ("sharm", [("Park Narodowy Ras Mohammed", "jedne z najlepszych raf na świecie"),
               ("Góra Mojżesza i klasztor św. Katarzyny", "nocne wejście na wschód słońca"),
               ("Kolorowy Kanion i Dahab", "wąwóz i nadmorskie miasteczko")]),
    ("marsa alam", [("Snorkeling z żółwiami w zatoce Abu Dabbab", "żółwie i diugonie przy brzegu"),
                    ("Rejs na rafę Sataya (delfiny)", "duża szansa na delfiny")]),
    ("egipt", [("Snorkeling na rafie", "Morze Czerwone to główna atrakcja"),
               ("Luksor lub Kair (cały dzień)", "zabytki starożytnego Egiptu")]),
    ("antalya", [("Rafting w kanionie Köprülü", "całodniowa przygoda dla aktywnych"),
                 ("Stare miasto Kaleiçi i wodospady Düden", "pół dnia w Antalyi"),
                 ("Demre, Myra i rejs nad zatopionym miastem Kekova", "starożytna Licja")]),
    ("turcja", [("Pamukkale (trawertyny) i Hierapolis", "białe tarasy, długi dzień w autokarze"),
                ("Rejs statkiem wzdłuż wybrzeża", "kąpiele w zatokach")]),
    ("kreta", [("Laguna Balos lub plaża Elafonisi", "najładniejsze plaże wyspy"),
               ("Knossos i Heraklion", "pałac Minotaura"),
               ("Wąwóz Samaria", "16 km trekkingu, dla wytrwałych"),
               ("Spinalonga i Agios Nikolaos", "wyspa-twierdza")]),
    ("rodos", [("Lindos z akropolem", "białe miasteczko nad zatoką"), ("Rejs na wyspę Symi", "kolorowy port")]),
    ("korfu", [("Paleokastritsa i rejs do grot", "lazurowe zatoki"), ("Wycieczka do Albanii (Butrint)", "jeden dzień, potrzebny dowód")]),
    ("zakynthos", [("Zatoka Wraku (Navagio) i Błękitne Groty", "najbardziej znany widok wyspy"),
                   ("Żółwie w zatoce Laganas", "rejs o poranku")]),
    ("grecja", [("Rejs po okolicznych zatokach", "kąpiele z łodzi"), ("Stare miasto i lokalna tawerna", "wieczór poza hotelem")]),
    ("teneryfa", [("Wulkan Teide (kolejka linowa)", "najwyższy szczyt Hiszpanii, zarezerwuj wcześniej"),
                  ("Loro Parque", "park zwierząt, dobry z dziećmi"),
                  ("Wąwóz Masca i klify Los Gigantes", "widoki z łodzi")]),
    ("majorka", [("Smocze Jaskinie (Cuevas del Drach)", "podziemne jezioro z koncertem"), ("Palma i katedra", "pół dnia w stolicy")]),
    ("costa del sol", [("Granada i Alhambra", "rezerwuj bilety tygodnie wcześniej"), ("Ronda", "miasto nad wąwozem")]),
    ("costa brava", [("Barcelona (cały dzień)", "Sagrada Família, rezerwuj online"), ("Girona i Besalú", "średniowieczne miasteczka")]),
    ("bulgaria", [("Stary Nesebar", "zabytki UNESCO na półwyspie"), ("Sozopol i rejs", "spokojniejsze miasteczko")]),
    ("chorwacja", [("Park Narodowy Krka", "wodospady"), ("Dubrownik lub Split", "stare miasto")]),
    ("tunezja", [("Sahara (2 dni)", "Douz, Chott el-Djerid, Matmata"), ("Kartagina i Sidi Bou Said", "biało-niebieskie miasteczko"),
                 ("Amfiteatr w El Jem", "rzymska arena")]),
    ("cypr", [("Góry Troodos i wioski", "chłodniej niż na wybrzeżu"), ("Cape Greco i Błękitna Laguna", "rejs i klify")]),
    ("albania", [("Butrint i Ksamil", "ruiny i plaże jak z Karaibów"), ("Gjirokastra", "kamienne miasto UNESCO")]),
    ("czarnogora", [("Zatoka Kotorska i Perast", "najpiękniejsza zatoka Adriatyku"), ("Klasztor Ostrog", "w skale")]),
    ("malta", [("Gozo i Comino (Blue Lagoon)", "rejs i kąpiel w lagunie"), ("Valletta i Mdina", "stolica i ciche miasto")]),
    ("algarve", [("Jaskinia Benagil (łódź lub kajak)", "najsłynniejsza jaskinia"), ("Lagos i Ponta da Piedade", "skały i zatoczki")]),
    ("madera", [("Spacer lewadą", "szlaki wzdłuż kanałów"), ("Pico do Arieiro", "wschód słońca nad chmurami")]),
]


def excursions_for(country: str, region: str | None, city: str | None) -> list[dict]:
    texts = [fold(city), fold(region), fold(country)]
    for key, items in EXCURSIONS:
        if any(key in t for t in texts if t):
            return [{"name": n, "why": w, "source": "popularne"} for n, w in items]
    return []


# --- packing list rules -----------------------------------------------------------------------

EU = {"hiszpania", "grecja", "bulgaria", "chorwacja", "cypr", "wlochy", "portugalia", "malta", "madera", "wyspy kanaryjskie", "francja"}
UK_PLUG = {"cypr", "malta", "zjednoczone emiraty arabskie"}
REEF = {"egipt", "jordania", "malediwy"}
ROCKY = {"chorwacja", "czarnogora", "grecja", "albania", "malta"}


def packing_list(o: Offer, temp: int | None, child_ages: list[int]) -> list[dict]:
    c = fold(o.country)
    docs = ["Dowód osobisty lub paszport", "EKUZ (karta NFZ)", "Polisa turystyczna"] if c in EU else [
        "Paszport (ważny min. 6 miesięcy od powrotu)", "Polisa turystyczna z kosztami leczenia",
    ]
    if c == "egipt":
        docs.append("Gotówka w USD na wizę (opłata przy przylocie)")
    if c == "turcja":
        docs.append("Paszport albo dowód (sprawdź aktualne zasady wjazdu)")
    docs += ["Wydruk lub PDF umowy i vouchera", "Karta płatnicza bez opłat za przewalutowanie"]
    clothes = ["Stroje kąpielowe (2–3)", "Lekkie ubrania i nakrycie głowy", "Klapki i wygodne buty"]
    if temp is not None and temp < 26:
        clothes.append("Bluza lub kurtka na wieczory")
    if o.meal_type in ("all_inclusive", "full_board", "half_board"):
        clothes.append("Długie spodnie na kolację (część hoteli wymaga)")
    health = ["Krem z filtrem SPF 50", "Okulary przeciwsłoneczne", "Leki stałe + przeciwbólowe", "Środek na biegunkę i elektrolity"]
    if c in REEF:
        health.append("Krem z filtrem bezpieczny dla rafy")
    gear = ["Ładowarki i powerbank"]
    if c in UK_PLUG:
        gear.append("Przejściówka do gniazdek typu G (brytyjskich)")
    if c in REEF:
        gear += ["Maska i rurka", "Buty do wody (rafa)"]
    elif c in ROCKY:
        gear.append("Buty do wody (kamieniste plaże)")
    gear.append("Wodoodporne etui na telefon")
    out = [
        {"category": "Dokumenty i pieniądze", "items": docs},
        {"category": "Ubrania", "items": clothes},
        {"category": "Zdrowie i słońce", "items": health},
        {"category": "Sprzęt", "items": gear},
    ]
    if child_ages or o.children:
        kids = ["Dokument dziecka (dowód lub paszport)", "Kremy i nakrycie głowy dla dzieci", "Zabawki do wody i rękawki"]
        if any(a < 3 for a in child_ages):
            kids += ["Pieluchy na pierwsze dni (w kurorcie drożej)", "Wózek parasolka"]
        out.append({"category": "Dla dzieci", "items": kids})
    return out


# --- day plan rules --------------------------------------------------------------------------


def _hour(t: str | None) -> int | None:
    try:
        return int(t.split(":")[0]) if t else None
    except (ValueError, AttributeError):
        return None


def rule_days(o: Offer, excursions: list[dict], pace: str) -> list[dict]:
    n = o.duration_nights
    days: list[dict] = []
    out_h, ret_h = _hour(o.outbound_time), _hour(o.return_time)
    first = ["Przylot i transfer do hotelu", "Zameldowanie, opaska, rozpoznanie terenu"]
    if out_h is not None and out_h >= 14:
        first = ["Wylot po południu: przylot wieczorem", "Kolacja i odpoczynek"]
    days.append({"day": 1, "date": o.departure_date.isoformat(), "title": "Przylot", "plan": first})
    every = {"relaks": 5, "zrownowazony": 3, "aktywny": 2}[pace]
    exc = list(excursions)
    for i in range(2, n + 1):
        d = o.departure_date + timedelta(days=i - 1)
        if exc and (i - 1) % every == 0 and i < n:
            e = exc.pop(0)
            days.append({"day": i, "date": d.isoformat(), "title": e["name"], "plan": [e["why"], "Wróć na kolację, wieczór spokojnie"]})
        else:
            days.append({"day": i, "date": d.isoformat(), "title": "Plaża i basen", "plan": ["Rano plaża (mniej słońca do 11)", "Popołudnie: basen lub spacer", "Wieczór: animacje albo miasteczko"]})
    last = ["Wymeldowanie (zwykle do 12)", "Transfer na lotnisko"]
    if ret_h is not None and ret_h >= 16:
        last = ["Wymeldowanie, bagaż w przechowalni", "Ostatnie godziny przy basenie", "Transfer na lotnisko"]
    days.append({"day": n + 1, "date": o.return_date.isoformat(), "title": "Powrót", "plan": last})
    return days


# --- Gemini ------------------------------------------------------------------------------------

SCHEMA = {
    "type": "object",
    "properties": {
        "days": {"type": "array", "items": {"type": "object", "properties": {
            "day": {"type": "integer"}, "title": {"type": "string"},
            "plan": {"type": "array", "items": {"type": "string"}}}, "required": ["day", "title", "plan"]}},
        "excursions": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "why": {"type": "string"}, "tip": {"type": "string"}}, "required": ["name", "why"]}},
        "packing_extra": {"type": "array", "items": {"type": "string"}},
        "tips": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["days", "excursions", "tips"],
}

SYSTEM = (
    "Jesteś doświadczonym rezydentem biura podróży. Piszesz po polsku, krótko i konkretnie. "
    "Układasz plan pobytu na podstawie podanych faktów. Nie wymyślaj cen, godzin otwarcia ani faktów o hotelu, "
    "których nie podano. Wycieczki fakultatywne podawaj tylko takie, które realnie są dostępne z tego regionu. "
    "Uwzględnij godziny lotów, tempo wypoczynku, wiek dzieci i ryzyka sezonowe."
)

_PRICE = re.compile(r"\d[\d\s.,]*\s*(zł|pln|eur|€|usd|\$)", re.I)


def _clean(text: str) -> str:
    return _PRICE.sub("(cena u rezydenta)", text.strip())[:300]


def _facts(o: Offer, req: ItineraryRequest, temp: int | None, risks: list[dict]) -> dict:
    return {
        "hotel": o.hotel_name, "kraj": o.country, "region": o.region, "miejscowosc": o.city,
        "przylot": o.departure_date.isoformat(), "powrot": o.return_date.isoformat(), "noce": o.duration_nights,
        "godzina_wylotu_z_polski": o.outbound_time, "godzina_wylotu_powrotnego": o.return_time,
        "wylot_z": canonical_airport(o.departure_city), "wyzywienie": MEAL_LABELS_PL.get(o.meal_type, o.meal_type),
        "doroslych": o.adults, "dzieci": o.children, "wiek_dzieci": req.child_ages,
        "tempo": req.pace, "zainteresowania": req.interests,
        "srednia_temp_max_c_przyblizona": temp, "ryzyka_sezonowe": [r["title"] for r in risks],
    }


async def _gemini_plan(o: Offer, req: ItineraryRequest, temp: int | None, risks: list[dict]) -> dict:
    prompt = (
        "Fakty o wyjeździe (JSON):\n" + json.dumps(_facts(o, req, temp, risks), ensure_ascii=False)
        + f"\n\nUłóż plan na każdy z {o.duration_nights + 1} dni (dzień 1 = przylot, ostatni = powrót), "
        "3–6 wycieczek fakultatywnych z krótkim uzasadnieniem i wskazówką, dodatkowe rzeczy do spakowania "
        "specyficzne dla tego miejsca i 3–5 praktycznych porad."
    )
    raw = await generate_json(system=SYSTEM, prompt=prompt, schema=SCHEMA, temperature=0.4)
    days = []
    for i, d in enumerate(raw.get("days") or []):
        if not isinstance(d, dict):
            continue
        day_no = i + 1
        days.append({
            "day": day_no,
            "date": (o.departure_date + timedelta(days=day_no - 1)).isoformat(),
            "title": _clean(str(d.get("title", "")))[:80],
            "plan": [_clean(str(x)) for x in (d.get("plan") or [])][:6],
        })
    days = days[: o.duration_nights + 1]
    exc = [
        {"name": _clean(str(e.get("name", "")))[:100], "why": _clean(str(e.get("why", ""))), "tip": _clean(str(e.get("tip", ""))), "source": "gemini"}
        for e in raw.get("excursions") or [] if isinstance(e, dict) and e.get("name")
    ][:6]
    if len(days) < 2:
        raise GeminiError("plan too short")
    return {
        "days": days,
        "excursions": exc,
        "packing_extra": [_clean(str(x)) for x in raw.get("packing_extra") or []][:10],
        "tips": [_clean(str(x)) for x in raw.get("tips") or []][:6],
    }


def _cache_key(o: Offer, req: ItineraryRequest) -> str:
    # Every input of the prompt is part of the key, so a changed flight time, board or party
    # after a re-import never reuses a plan made for other trip facts.
    facts = {**_facts(o, req, None, []), "zainteresowania": sorted(req.interests)}
    raw = json.dumps([str(o.id), facts], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


async def plan_itinerary(session: AsyncSession, o: Offer, req: ItineraryRequest) -> dict:
    key = _cache_key(o, req)
    cache = await load_json(session, ITINERARY_CACHE_KEY) or {}
    if not req.refresh and key in cache:
        return {**cache[key], "cached": True}

    temp = max_temp(o.country, o.region, o.departure_date.month)
    risks = seasonal_risks(o.country, o.region, o.departure_date, o.return_date)
    excursions = excursions_for(o.country, o.region, o.city)
    packing = packing_list(o, temp, req.child_ages)
    source, warning = "rules", None
    result: dict
    if gemini_enabled():
        try:
            g = await _gemini_plan(o, req, temp, risks)
            if g["packing_extra"]:
                packing.append({"category": "Specjalnie na ten wyjazd", "items": g["packing_extra"]})
            result = {"days": g["days"], "excursions": g["excursions"] or excursions, "tips": g["tips"]}
            source = "gemini"
        except GeminiError as exc:
            logger.warning("Itinerary: Gemini failed, using rules: %s", exc)
            warning = "Gemini nie odpowiedział, plan ułożony regułami."
    if source == "rules":
        tips = ["Wycieczki kupione u rezydenta są droższe, ale ubezpieczone i z odbiorem z hotelu."]
        tips += [f"{r['title']}: {r['detail']}" for r in risks[:2]]
        result = {"days": rule_days(o, excursions, req.pace), "excursions": excursions, "tips": tips}
    out = {
        **result,
        "packing": packing,
        "source": source,
        "gemini_configured": gemini_enabled(),
        "warning": warning,
        "approx_max_temp_c": temp,
        "generated_at": datetime.now(UTC).isoformat(),
        "note": "Ceny wycieczek sprawdzaj u rezydenta lub lokalnie: aplikacja ich nie zna.",
    }
    if source == "gemini":  # rules are cheap, don't fill the cache with them
        cache[key] = out
        if len(cache) > CACHE_MAX:
            for k in sorted(cache, key=lambda k: cache[k].get("generated_at", ""))[: len(cache) - CACHE_MAX]:
                cache.pop(k, None)
        await save_json(session, ITINERARY_CACHE_KEY, cache)
        await session.commit()
    return {**out, "cached": False}
