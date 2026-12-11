"""Resolve an offer's destination (country + region/city) to coordinates.

Order: a manual override or earlier result stored in ``destination_locations`` -> the built-in
table below (resort areas the providers sell most) -> Open-Meteo geocoding of the city, then the
region -> the country's main resort area. Coordinates only need to be good to ~20 km: climate
data comes from a ~25 km grid.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enrichment import DestinationLocation

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


@dataclass(frozen=True)
class Location:
    key: str
    label: str
    latitude: float
    longitude: float
    source: str  # manual | curated | geocoding | country_fallback


def fold(text: str | None) -> str:
    """Lowercase, strip diacritics and punctuation: "Słoneczny Brzeg" -> "sloneczny brzeg"."""
    if not text:
        return ""
    text = text.replace("ł", "l").replace("Ł", "L")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


# Polish country name (folded) -> ISO 3166-1 alpha-2, used to filter geocoding results.
COUNTRY_CODES: dict[str, str] = {
    "hiszpania": "ES", "grecja": "GR", "turcja": "TR", "egipt": "EG", "bulgaria": "BG",
    "chorwacja": "HR", "cypr": "CY", "tunezja": "TN", "albania": "AL", "wlochy": "IT",
    "portugalia": "PT", "czarnogora": "ME", "malta": "MT", "maroko": "MA",
    "zjednoczone emiraty arabskie": "AE", "dominikana": "DO", "meksyk": "MX",
    "tanzania": "TZ", "malediwy": "MV", "tajlandia": "TH", "kuba": "CU", "jordania": "JO",
    "oman": "OM", "kenia": "KE", "sri lanka": "LK", "wietnam": "VN", "madera": "PT",
    "wyspy kanaryjskie": "ES", "francja": "FR", "gruzja": "GE", "cypr polnocny": "CY",
}

# (lat, lon) of popular resort areas, keyed by folded region/city name.
CURATED: dict[str, tuple[float, float]] = {
    # Hiszpania + Wyspy Kanaryjskie / Baleary
    "costa brava": (41.70, 2.85), "costa dorada": (41.07, 1.10), "costa daurada": (41.07, 1.10),
    "costa del sol": (36.60, -4.55), "costa de la luz": (36.50, -6.25),
    "costa blanca": (38.54, -0.13), "costa de almeria": (36.75, -2.12),
    "costa calida": (37.75, -0.80), "majorka": (39.57, 2.65), "mallorca": (39.57, 2.65),
    "minorka": (39.95, 4.05), "menorca": (39.95, 4.05), "ibiza": (38.91, 1.43),
    "teneryfa": (28.05, -16.72), "gran canaria": (27.77, -15.58), "lanzarote": (28.92, -13.66),
    "fuerteventura": (28.36, -14.05), "la palma": (28.68, -17.76),
    "barcelona": (41.39, 2.17), "malaga": (36.72, -4.42),
    # Grecja
    "kreta": (35.33, 25.13), "heraklion": (35.34, 25.13), "chania": (35.51, 24.02),
    "rethymnon": (35.37, 24.47), "lasithi": (35.19, 25.72), "rodos": (36.43, 28.22),
    "zakynthos": (37.78, 20.90), "korfu": (39.62, 19.92), "kos": (36.89, 27.29),
    "santorini": (36.40, 25.46), "mykonos": (37.45, 25.33), "kefalonia": (38.18, 20.49),
    "lefkada": (38.83, 20.70), "thassos": (40.78, 24.71), "lesbos": (39.11, 26.55),
    "samos": (37.75, 26.98), "skiathos": (39.16, 23.49), "chalkidiki": (40.25, 23.55),
    "halkidiki": (40.25, 23.55), "riwiera olimpijska": (40.27, 22.60), "evia": (38.62, 23.60),
    "karpathos": (35.51, 27.21), "peloponez": (37.03, 22.11), "parga": (39.28, 20.40),
    # Turcja
    "riwiera turecka": (36.85, 31.10), "antalya": (36.88, 30.70), "alanya": (36.54, 31.99),
    "side": (36.77, 31.39), "belek": (36.86, 31.06), "kemer": (36.60, 30.56),
    "lara": (36.85, 30.83), "bodrum": (37.03, 27.43), "marmaris": (36.85, 28.27),
    "fethiye": (36.62, 29.12), "dalaman": (36.77, 28.80), "kusadasi": (37.86, 27.26),
    "didim": (37.37, 27.27), "riwiera egejska": (37.40, 27.30), "cesme": (38.32, 26.30),
    "stambul": (41.01, 28.98),
    # Egipt
    "hurghada": (27.26, 33.81), "marsa alam": (25.07, 34.89), "sharm el sheikh": (27.92, 34.33),
    "el gouna": (27.39, 33.68), "sahl hasheesh": (27.06, 33.88), "makadi bay": (26.99, 33.90),
    "soma bay": (26.85, 33.99), "safaga": (26.73, 33.94), "marsa matrouh": (31.35, 27.24),
    "el alamein": (30.83, 28.95), "taba": (29.49, 34.89),
    # Bułgaria, Chorwacja, Czarnogóra, Albania
    "riwiera bulgarska": (42.69, 27.71), "sloneczny brzeg": (42.69, 27.71),
    "zlote piaski": (43.28, 28.04), "nesebar": (42.66, 27.73), "sozopol": (42.42, 27.70),
    "obzor": (42.82, 27.88), "albena": (43.37, 28.08), "warna": (43.21, 27.91),
    "istria": (45.20, 13.75), "dalmacja": (43.51, 16.44), "makarska": (43.30, 17.02),
    "riwiera makarska": (43.30, 17.02), "dubrownik": (42.65, 18.09), "split": (43.51, 16.44),
    "kvarner": (45.10, 14.50), "budva": (42.29, 18.84), "kotor": (42.42, 18.77),
    "ulcinj": (41.93, 19.21), "durres": (41.32, 19.45), "saranda": (39.87, 20.01),
    "wlora": (40.47, 19.49), "vlora": (40.47, 19.49), "riwiera albanska": (40.10, 19.75),
    # Cypr, Tunezja, Malta, Maroko, Portugalia, Włochy
    "pafos": (34.77, 32.42), "paphos": (34.77, 32.42), "larnaka": (34.92, 33.63),
    "larnaca": (34.92, 33.63), "ayia napa": (34.99, 34.00), "protaras": (35.01, 34.06),
    "limassol": (34.68, 33.04), "djerba": (33.81, 10.86), "dzerba": (33.81, 10.86),
    "hammamet": (36.40, 10.61), "monastir": (35.77, 10.83), "sousse": (35.83, 10.64),
    "mahdia": (35.50, 11.06), "malta": (35.92, 14.43), "agadir": (30.43, -9.60),
    "marrakesz": (31.63, -7.99), "algarve": (37.09, -8.25), "madera": (32.65, -16.91),
    "sycylia": (37.60, 14.02), "sardynia": (40.12, 9.01), "kalabria": (38.90, 16.60),
    "apulia": (40.79, 17.10), "rimini": (44.06, 12.57),
    # Daleko
    "dubaj": (25.20, 55.27), "abu dhabi": (24.45, 54.38), "ras al khaimah": (25.79, 55.94),
    "zanzibar": (-6.16, 39.19), "punta cana": (18.58, -68.40), "puerto plata": (19.79, -70.69),
    "cancun": (21.16, -86.85), "riviera maya": (20.63, -87.07), "playa del carmen": (20.63, -87.07),
    "atol male": (4.18, 73.51), "atol ari": (3.86, 72.83), "phuket": (7.88, 98.39),
    "aqaba": (29.53, 35.01), "salalah": (17.02, 54.09), "varadero": (23.15, -81.24),
}

# Main resort area per country, used only when nothing more precise is known.
COUNTRY_FALLBACK: dict[str, str] = {
    "hiszpania": "costa del sol", "grecja": "kreta", "turcja": "riwiera turecka",
    "egipt": "hurghada", "bulgaria": "sloneczny brzeg", "chorwacja": "dalmacja",
    "cypr": "pafos", "tunezja": "djerba", "albania": "durres", "wlochy": "sycylia",
    "portugalia": "algarve", "czarnogora": "budva", "malta": "malta", "maroko": "agadir",
    "zjednoczone emiraty arabskie": "dubaj", "dominikana": "punta cana", "meksyk": "cancun",
    "tanzania": "zanzibar", "malediwy": "atol male", "wyspy kanaryjskie": "teneryfa",
    "madera": "madera", "jordania": "aqaba", "oman": "salalah", "kuba": "varadero",
}

# Regions the "Sinai only" visa covers (see trip_cost).
SINAI_REGIONS = {"sharm el sheikh", "taba", "dahab", "nuweiba", "synaj"}


def destination_key(country: str, region: str | None, city: str | None) -> str:
    return "|".join([fold(country), fold(region), fold(city)])


def _curated(name: str | None) -> tuple[float, float] | None:
    folded = fold(name)
    if not folded:
        return None
    if folded in CURATED:
        return CURATED[folded]
    # "Kreta - Heraklion", "Turcja Egejska / Bodrum": try each part, most specific last.
    for part in reversed(re.split(r"\s*(?:/|-|,|\()\s*", name or "")):
        if fold(part) in CURATED:
            return CURATED[fold(part)]
    return None


async def _geocode(client: httpx.AsyncClient, name: str, country_code: str | None):
    resp = await client.get(
        GEOCODING_URL, params={"name": name, "count": 10, "language": "pl", "format": "json"}
    )
    resp.raise_for_status()
    results = resp.json().get("results") or []
    if country_code:
        results = [r for r in results if r.get("country_code") == country_code]
    if not results:
        return None
    best = results[0]
    return float(best["latitude"]), float(best["longitude"]), best.get("name") or name


async def resolve_location(
    session: AsyncSession,
    country: str,
    region: str | None,
    city: str | None,
    client: httpx.AsyncClient | None = None,
) -> Location | None:
    """Coordinates for a destination, cached in the database. None if nothing matches."""
    key = destination_key(country, region, city)
    stored = (
        await session.execute(select(DestinationLocation).where(DestinationLocation.key == key))
    ).scalar_one_or_none()
    if stored:
        return Location(key, stored.label, stored.latitude, stored.longitude, stored.source)

    label = ", ".join(p for p in (city, region, country) if p)
    found: tuple[float, float, str, str] | None = None
    for name in (city, region):
        coords = _curated(name)
        if coords:
            found = (*coords, label, "curated")
            break

    if not found:
        code = COUNTRY_CODES.get(fold(country))
        own_client = client is None
        client = client or httpx.AsyncClient(timeout=15)
        try:
            for name in (city, region):
                if not name:
                    continue
                try:
                    hit = await _geocode(client, name, code)
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    logger.warning("Geocoding %r failed: %s", name, exc)
                    hit = None
                if hit:
                    found = (hit[0], hit[1], label, "geocoding")
                    break
        finally:
            if own_client:
                await client.aclose()

    if not found:
        fallback = COUNTRY_FALLBACK.get(fold(country))
        if fallback:
            found = (*CURATED[fallback], f"{country} (okolice: {fallback.title()})", "country_fallback")

    if not found:
        return None

    lat, lon, label, source = found
    row = DestinationLocation(key=key, label=label, latitude=lat, longitude=lon, source=source)
    session.add(row)
    await session.flush()
    return Location(key, label, lat, lon, source)


async def set_manual_location(
    session: AsyncSession, key: str, label: str, latitude: float, longitude: float
) -> Location:
    row = (
        await session.execute(select(DestinationLocation).where(DestinationLocation.key == key))
    ).scalar_one_or_none()
    if row is None:
        row = DestinationLocation(key=key, label=label, latitude=latitude, longitude=longitude, source="manual")
        session.add(row)
    else:
        row.label, row.latitude, row.longitude, row.source = label, latitude, longitude, "manual"
    await session.flush()
    return Location(key, label, latitude, longitude, "manual")
