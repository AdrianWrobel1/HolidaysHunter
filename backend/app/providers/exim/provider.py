"""Exim Tours (exim.pl) importer.

exim.pl runs DER Touristik's booking platform. The results page calls a public JSON
endpoint (checked live Dec 2026):

    GET https://www.exim.pl/api/searchapi/getsearchresult?<the results page's own query>

Query keys (from the site's search form): ``d`` destination ids joined with ``|``,
``dd``/``rd`` first and last departure day, ``nn`` allowed nights, ``ac1`` adults,
``kc1`` children, ``ka1`` children's ages joined with ``|``, ``ic1`` infants, ``to``
departure airport ids, ``pitg``/``pstg`` page size and items to skip. Each result is the
cheapest term of one hotel inside the date range, with the price computed for the party.

Destination ids per country come from ``/api/searchfilter/getfilter`` (the site's own
destination picker). Plain httpx, no browser, no bot protection.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

import httpx

from app.core.party import Party
from app.providers.base import BaseProvider
from app.providers.common import departure_windows

logger = logging.getLogger(__name__)

BASE_URL = "https://www.exim.pl"
SEARCH_URL = f"{BASE_URL}/api/searchapi/getsearchresult"
FILTER_URL = f"{BASE_URL}/api/searchfilter/getfilter"
HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "accept": "application/json, text/plain, */*",
    "accept-language": "pl-PL,pl;q=0.9",
    "referer": f"{BASE_URL}/wyszukanie",
}
PAGE_SIZE = 100
MAX_PAGES = 2
NIGHTS = "|".join(str(n) for n in range(5, 15))
# Polish departure airports of the site's default filter (Exim also flies from Berlin and
# Dresden; those are left out). Ids from getfilter -> airports, checked Dec 2026.
POLISH_AIRPORTS: dict[str, int] = {
    "Bydgoszcz": 4401,
    "Gdańsk": 1149,
    "Katowice": 1862,
    "Kraków": 1825,
    "Lublin": 4382,
    "Łódź": 4378,
    "Poznań": 2854,
    "Rzeszów": 3095,
    "Warszawa": 3850,
    "Warszawa - Modlin": 4380,
    "Warszawa - Radom": 4381,
    "Wrocław": 3911,
}
_DESTINATIONS_TTL = 6 * 3600
_destinations_cache: tuple[float, dict[str, list[str]]] | None = None


def parse_destinations(filter_json: dict[str, Any]) -> dict[str, list[str]]:
    """Country name -> destination ids, from the site's destination picker."""
    from app.core.countries import normalize_country_name

    geo = ((filter_json.get("filterValuesApiResponseModel") or {}).get("geo") or {}).get(
        "categories"
    ) or []
    out: dict[str, list[str]] = {}
    for category in geo:
        for country in category.get("children") or []:
            ids = [
                str(child.get("id", "")).removeprefix("dest")
                for child in country.get("children") or []
                if str(child.get("id", "")).startswith("dest")
            ]
            if not ids and str(country.get("id", "")).startswith("dest"):
                ids = [str(country["id"]).removeprefix("dest")]
            if ids:
                name = normalize_country_name(country.get("name"))
                out[name] = sorted(set(out.get(name, [])) | set(ids))
    return out


def airport_ids(departure_cities: list[str] | None) -> list[int]:
    """Exim airport ids for the configured departure cities (all Polish ones by default)."""
    if not departure_cities:
        return list(POLISH_AIRPORTS.values())
    wanted = {c.strip().lower() for c in departure_cities}
    ids = [
        i
        for name, i in POLISH_AIRPORTS.items()
        if name.lower() in wanted or name.split(" - ")[0].lower() in wanted
    ]
    return ids or list(POLISH_AIRPORTS.values())


def search_params(
    destination_ids: list[str],
    first: date,
    last: date,
    party: Party | None,
    airports: list[int],
    skip: int = 0,
) -> dict[str, str]:
    adults = party.adults if party else 2
    params = {
        "ds": "0",
        "tt": "1",  # by plane
        "d": "|".join(destination_ids),
        "dd": first.isoformat(),
        "rd": last.isoformat(),
        "er": "0",
        "isss": "0",
        "nn": NIGHTS,
        "ac1": str(adults),
        "kc1": "0",
        "ic1": "0",
        "sc": "residential",
        "to": "|".join(str(a) for a in airports),
        "pitg": str(PAGE_SIZE),
        "pstg": str(skip),
    }
    if party and party.child_birth_dates:
        ages = party.ages_on(first)
        params["kc1"] = str(len(ages))
        params["ka1"] = "|".join(str(a) for a in ages)
    return params


class EximProvider(BaseProvider):
    """Imports Exim Tours package holidays for one country (and optionally one family)."""

    async def fetch_offers(
        self, filter_params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        from app.core.countries import normalize_country_name

        filter_params = filter_params or {}
        country_param = filter_params.get("country")
        country = (
            country_param[0] if isinstance(country_param, list) and country_param else country_param
        )
        if not country:
            logger.error("Exim: no country given")
            return []
        country = normalize_country_name(str(country))
        party = Party.from_dict(filter_params.get("party"))
        airports = airport_ids(filter_params.get("departure_city"))

        async with httpx.AsyncClient(timeout=60.0, headers=HEADERS) as client:
            destinations = await self._destinations(client)
            ids = destinations.get(country)
            if not ids:
                logger.info("Exim: %s is not in Exim's destinations", country)
                return []
            offers: list[dict[str, Any]] = []
            seen: set[str] = set()
            for first, last in departure_windows(date.today()):
                for page in range(MAX_PAGES):
                    params = search_params(ids, first, last, party, airports, skip=page * PAGE_SIZE)
                    try:
                        resp = await client.get(SEARCH_URL, params=params)
                    except httpx.HTTPError as exc:
                        logger.error("Exim: request failed for %s %s: %s", country, first, exc)
                        break
                    if resp.status_code != 200:
                        logger.error("Exim: HTTP %s for %s %s", resp.status_code, country, first)
                        break
                    data = resp.json()
                    tours = [t for t in data.get("tours") or [] if isinstance(t, dict)]
                    for tour in tours:
                        key = str(tour.get("detailUrl"))
                        if key not in seen:
                            seen.add(key)
                            offers.append(tour)
                    total = int(data.get("toursCount") or 0)
                    if len(tours) < PAGE_SIZE or (page + 1) * PAGE_SIZE >= total:
                        break
        logger.info(
            "Exim: %d offers for %s%s", len(offers), country, f" ({party.label()})" if party else ""
        )
        return offers

    async def _destinations(self, client: httpx.AsyncClient) -> dict[str, list[str]]:
        global _destinations_cache
        if _destinations_cache and time.monotonic() - _destinations_cache[0] < _DESTINATIONS_TTL:
            return _destinations_cache[1]
        try:
            resp = await client.get(FILTER_URL, params={"segmentCode": "residential"})
            resp.raise_for_status()
            parsed = parse_destinations(resp.json())
        except Exception as exc:
            logger.error("Exim: destination list failed: %s", exc)
            return _destinations_cache[1] if _destinations_cache else {}
        _destinations_cache = (time.monotonic(), parsed)
        return parsed
