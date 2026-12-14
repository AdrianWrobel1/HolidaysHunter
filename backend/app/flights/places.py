"""Airport / city names for flights.

Polish departure airports are built in. Destination names come from the
Travelpayouts static data (Polish locale, no token needed), cached in memory
for a day, with a built-in fallback for popular destinations so the UI never
shows bare codes when that download fails.
"""

import logging
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Place:
    code: str
    name: str
    country_code: str | None = None
    country: str | None = None
    # City centre from the Travelpayouts data (None for built-in fallback names).
    lat: float | None = None
    lon: float | None = None


# IATA city codes Aviasales accepts as origin. WAW covers Chopin + Modlin.
POLISH_AIRPORTS: list[Place] = [
    Place("WAW", "Warszawa (Chopin + Modlin)", "PL", "Polska"),
    Place("KRK", "Kraków", "PL", "Polska"),
    Place("KTW", "Katowice", "PL", "Polska"),
    Place("GDN", "Gdańsk", "PL", "Polska"),
    Place("WRO", "Wrocław", "PL", "Polska"),
    Place("POZ", "Poznań", "PL", "Polska"),
    Place("RZE", "Rzeszów", "PL", "Polska"),
    Place("LUZ", "Lublin", "PL", "Polska"),
    Place("SZZ", "Szczecin", "PL", "Polska"),
    Place("BZG", "Bydgoszcz", "PL", "Polska"),
    Place("LCJ", "Łódź", "PL", "Polska"),
    Place("SZY", "Olsztyn-Mazury", "PL", "Polska"),
    Place("RDO", "Radom", "PL", "Polska"),
]
POLISH_AIRPORT_CODES = {p.code for p in POLISH_AIRPORTS}

COUNTRY_NAMES_PL: dict[str, str] = {
    "PL": "Polska",
    "ES": "Hiszpania",
    "IT": "Włochy",
    "GR": "Grecja",
    "PT": "Portugalia",
    "FR": "Francja",
    "GB": "Wielka Brytania",
    "IE": "Irlandia",
    "DE": "Niemcy",
    "NL": "Holandia",
    "BE": "Belgia",
    "AT": "Austria",
    "CH": "Szwajcaria",
    "CZ": "Czechy",
    "HU": "Węgry",
    "HR": "Chorwacja",
    "ME": "Czarnogóra",
    "AL": "Albania",
    "BG": "Bułgaria",
    "RO": "Rumunia",
    "CY": "Cypr",
    "MT": "Malta",
    "TR": "Turcja",
    "EG": "Egipt",
    "TN": "Tunezja",
    "MA": "Maroko",
    "AE": "Zjednoczone Emiraty Arabskie",
    "JO": "Jordania",
    "IL": "Izrael",
    "GE": "Gruzja",
    "NO": "Norwegia",
    "SE": "Szwecja",
    "DK": "Dania",
    "FI": "Finlandia",
    "IS": "Islandia",
    "LV": "Łotwa",
    "LT": "Litwa",
    "EE": "Estonia",
    "UA": "Ukraina",
    "US": "Stany Zjednoczone",
    "TH": "Tajlandia",
    "LK": "Sri Lanka",
    "MV": "Malediwy",
    "MX": "Meksyk",
    "DO": "Dominikana",
    "CV": "Republika Zielonego Przylądka",
    "OM": "Oman",
    "QA": "Katar",
    "JP": "Japonia",
    "VN": "Wietnam",
    "ID": "Indonezja",
    "KE": "Kenia",
    "TZ": "Tanzania",
    "BA": "Bośnia i Hercegowina",
    "RS": "Serbia",
    "MK": "Macedonia Północna",
    "SI": "Słowenia",
    "SK": "Słowacja",
    "LU": "Luksemburg",
}

# Fallback names for popular destinations from Poland (code, name, country code).
_FALLBACK: list[tuple[str, str, str]] = [
    ("BCN", "Barcelona", "ES"),
    ("MAD", "Madryt", "ES"),
    ("AGP", "Malaga", "ES"),
    ("ALC", "Alicante", "ES"),
    ("PMI", "Palma de Mallorca", "ES"),
    ("VLC", "Walencja", "ES"),
    ("TCI", "Teneryfa", "ES"),
    ("TFS", "Teneryfa Południe", "ES"),
    ("LPA", "Gran Canaria", "ES"),
    ("ACE", "Lanzarote", "ES"),
    ("FUE", "Fuerteventura", "ES"),
    ("SVQ", "Sewilla", "ES"),
    ("IBZ", "Ibiza", "ES"),
    ("ROM", "Rzym", "IT"),
    ("MIL", "Mediolan", "IT"),
    ("NAP", "Neapol", "IT"),
    ("VCE", "Wenecja", "IT"),
    ("BGY", "Bergamo", "IT"),
    ("CTA", "Katania", "IT"),
    ("PMO", "Palermo", "IT"),
    ("BRI", "Bari", "IT"),
    ("BLQ", "Bolonia", "IT"),
    ("PSA", "Piza", "IT"),
    ("CAG", "Cagliari", "IT"),
    ("ATH", "Ateny", "GR"),
    ("HER", "Heraklion", "GR"),
    ("CHQ", "Chania", "GR"),
    ("RHO", "Rodos", "GR"),
    ("CFU", "Korfu", "GR"),
    ("ZTH", "Zakynthos", "GR"),
    ("KGS", "Kos", "GR"),
    ("SKG", "Saloniki", "GR"),
    ("LIS", "Lizbona", "PT"),
    ("OPO", "Porto", "PT"),
    ("FAO", "Faro", "PT"),
    ("FNC", "Madera", "PT"),
    ("PAR", "Paryż", "FR"),
    ("NCE", "Nicea", "FR"),
    ("LON", "Londyn", "GB"),
    ("EDI", "Edynburg", "GB"),
    ("DUB", "Dublin", "IE"),
    ("BER", "Berlin", "DE"),
    ("AMS", "Amsterdam", "NL"),
    ("EIN", "Eindhoven", "NL"),
    ("BRU", "Bruksela", "BE"),
    ("VIE", "Wiedeń", "AT"),
    ("PRG", "Praga", "CZ"),
    ("BUD", "Budapeszt", "HU"),
    ("SPU", "Split", "HR"),
    ("DBV", "Dubrownik", "HR"),
    ("ZAD", "Zadar", "HR"),
    ("TGD", "Podgorica", "ME"),
    ("TIV", "Tivat", "ME"),
    ("TIA", "Tirana", "AL"),
    ("BOJ", "Burgas", "BG"),
    ("VAR", "Warna", "BG"),
    ("SOF", "Sofia", "BG"),
    ("LCA", "Larnaka", "CY"),
    ("PFO", "Pafos", "CY"),
    ("MLA", "Malta", "MT"),
    ("IST", "Stambuł", "TR"),
    ("AYT", "Antalya", "TR"),
    ("DLM", "Dalaman", "TR"),
    ("BJV", "Bodrum", "TR"),
    ("HRG", "Hurghada", "EG"),
    ("SSH", "Szarm el-Szejk", "EG"),
    ("RMF", "Marsa Alam", "EG"),
    ("NBE", "Enfida", "TN"),
    ("DJE", "Dżerba", "TN"),
    ("RAK", "Marrakesz", "MA"),
    ("AGA", "Agadir", "MA"),
    ("DXB", "Dubaj", "AE"),
    ("AUH", "Abu Zabi", "AE"),
    ("AQJ", "Akaba", "JO"),
    ("TLV", "Tel Awiw", "IL"),
    ("KUT", "Kutaisi", "GE"),
    ("TBS", "Tbilisi", "GE"),
    ("OSL", "Oslo", "NO"),
    ("STO", "Sztokholm", "SE"),
    ("CPH", "Kopenhaga", "DK"),
    ("HEL", "Helsinki", "FI"),
    ("REK", "Reykjavik", "IS"),
    ("RIX", "Ryga", "LV"),
    ("VNO", "Wilno", "LT"),
    ("TLL", "Tallin", "EE"),
    ("NYC", "Nowy Jork", "US"),
    ("BKK", "Bangkok", "TH"),
    ("HKT", "Phuket", "TH"),
    ("CMB", "Kolombo", "LK"),
    ("MLE", "Male", "MV"),
    ("CUN", "Cancún", "MX"),
    ("PUJ", "Punta Cana", "DO"),
    ("SID", "Sal", "CV"),
    ("MCT", "Maskat", "OM"),
    ("DOH", "Doha", "QA"),
    ("ZNZ", "Zanzibar", "TZ"),
    ("MBA", "Mombasa", "KE"),
    ("DPS", "Bali", "ID"),
    ("SGN", "Ho Chi Minh", "VN"),
]

_cache: dict[str, Place] = {
    code: Place(code, name, cc, COUNTRY_NAMES_PL.get(cc)) for code, name, cc in _FALLBACK
}
_cache.update({p.code: p for p in POLISH_AIRPORTS})
_loaded_at: float = 0.0
_TTL = 24 * 3600


def _parse_cities(cities: list[dict], countries: list[dict]) -> dict[str, Place]:
    country_names = {
        c.get("code"): (c.get("name") or COUNTRY_NAMES_PL.get(c.get("code") or ""))
        for c in countries
        if c.get("code")
    }
    out: dict[str, Place] = {}
    for c in cities:
        code = (c.get("code") or "").upper()
        name = c.get("name") or (c.get("name_translations") or {}).get("en")
        if len(code) != 3 or not name:
            continue
        cc = c.get("country_code")
        coords = c.get("coordinates") or {}
        try:
            lat, lon = float(coords["lat"]), float(coords["lon"])
        except (KeyError, TypeError, ValueError):
            lat = lon = None
        out[code] = Place(
            code, name, cc, COUNTRY_NAMES_PL.get(cc or "") or country_names.get(cc), lat, lon
        )
    return out


async def refresh_places(client: httpx.AsyncClient | None = None) -> int:
    """Download Polish city/country names. Returns how many cities are known."""
    global _loaded_at
    own = client is None
    client = client or httpx.AsyncClient(timeout=20.0)
    try:
        base = settings.travelpayouts_base_url.rstrip("/")
        cities = (await client.get(f"{base}/data/pl/cities.json")).json()
        countries = (await client.get(f"{base}/data/pl/countries.json")).json()
        parsed = _parse_cities(cities, countries)
        if parsed:
            _cache.update(parsed)
            _cache.update({p.code: p for p in POLISH_AIRPORTS})
        _loaded_at = time.monotonic()
        return len(parsed)
    except Exception as exc:  # network or format problem: keep the fallback names
        logger.warning("Flights: could not load city names: %s", exc)
        _loaded_at = time.monotonic()  # don't retry on every request
        return 0
    finally:
        if own:
            await client.aclose()


async def ensure_places() -> None:
    if not settings.flights_enabled:
        return
    if not _loaded_at or time.monotonic() - _loaded_at > _TTL:
        await refresh_places()


def place(code: str | None) -> Place:
    code = (code or "").upper()
    return _cache.get(code) or Place(code, code)


def search_places(query: str, limit: int = 15) -> list[Place]:
    q = query.strip().lower()
    if not q:
        return []
    exact = [p for p in _cache.values() if p.code.lower() == q]
    starts = [p for p in _cache.values() if p.name.lower().startswith(q) and p not in exact]
    country = [
        p
        for p in _cache.values()
        if p not in exact and p not in starts and (p.country or "").lower().startswith(q)
    ]
    return (exact + sorted(starts, key=lambda p: p.name) + sorted(country, key=lambda p: p.name))[
        :limit
    ]
