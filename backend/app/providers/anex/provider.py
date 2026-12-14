"""Anex Tour Polska (anextour.com.pl) importer.

anextour.com.pl is a Next.js front end over Anex's SAMO booking API at
``webapi.anextour.com.pl``. The results page calls (checked live Dec 2026):

    GET https://webapi.anextour.com.pl/search?SEARCH_TYPE=PACKET_TOUR&SEARCH_MODE=b2c
        &STATE=<country id>&TOWNFROM=<departure city slug>&ADULT=2&CHILD=1&AGES=7
        &CHECKIN_BEG=YYYYMMDD&CHECKIN_END=YYYYMMDD&NIGHTMIN=6&NIGHTMAX=14
        &CURRENCY=4&PRICE_PAGE=1&...

The answer lists hotels (cheapest term first) for one departure city, 40 per page. A date
range longer than about three weeks is refused ("not all data processed, refine the
search"), so we ask per two-week window. Country ids come from ``/search/States`` and
departure cities from ``/samo/searchtour/TownFroms``. Plain httpx, no bot protection.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

import httpx

from app.core.party import Party
from app.providers.base import BaseProvider
from app.providers.common import departure_windows, slugify

logger = logging.getLogger(__name__)

API_URL = "https://webapi.anextour.com.pl"
SEARCH_URL = f"{API_URL}/search"
HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "accept": "application/json, text/plain, */*",
    "origin": "https://anextour.com.pl",
    "referer": "https://anextour.com.pl/",
}
# Two-week windows near departure, then monthly samples (longer ranges are refused).
WINDOWS: tuple[tuple[int, int], ...] = (
    (2, 16),
    (16, 30),
    (30, 44),
    (60, 74),
    (90, 104),
    (150, 164),
    (210, 224),
)
MAX_PAGES = 2
# Without configured departure cities: Anex's biggest Polish departure airports.
DEFAULT_TOWNS = ("warszawa", "katowice")
_CACHE_TTL = 6 * 3600
_states_cache: tuple[float, dict[str, int]] | None = None
_towns_cache: tuple[float, dict[str, str]] | None = None


def search_params(
    state: int, town: str, first: date, last: date, party: Party | None, page: int
) -> dict[str, str]:
    adults = party.adults if party else 2
    ages = party.ages_on(first) if party else []
    params = {
        "SEARCH_TYPE": "PACKET_TOUR",
        "SEARCH_MODE": "b2c",
        "STATE": str(state),
        "TOWNFROM": town,
        "ADULT": str(adults),
        "CHILD": str(len(ages)),
        "CHECKIN_BEG": first.strftime("%Y%m%d"),
        "CHECKIN_END": last.strftime("%Y%m%d"),
        "NIGHTMIN": "5",
        "NIGHTMAX": "14",
        "CURRENCY": "4",  # PLN
        "CHARTER": "True",
        "REGULAR": "True",
        "FREIGHT": "1",
        "FILTER": "1",
        "PARTITION_PRICE": "32",
        "PRICE_PAGE": str(page),
        "RECONPAGE": "40",
        "SORT_TYPE": "0",
        "THE_BEST_AT_TOP": "true",
        "COSTMIN": "",
        "COSTMAX": "",
    }
    if ages:
        params["AGES"] = ",".join(str(a) for a in ages)
    return params


def town_slugs(departure_cities: list[str] | None, towns: dict[str, str]) -> list[str]:
    """Anex city slugs ("warszawa") for the configured departure cities."""
    if not departure_cities:
        return [t for t in DEFAULT_TOWNS if not towns or t in towns.values()] or list(DEFAULT_TOWNS)
    wanted = {slugify(c.split(" - ")[0]) for c in departure_cities}
    return [
        slug for name, slug in towns.items() if slugify(name) in wanted or slug in wanted
    ] or list(DEFAULT_TOWNS)


class AnexProvider(BaseProvider):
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
            return []
        country = normalize_country_name(str(country))
        party = Party.from_dict(filter_params.get("party"))
        offers: list[dict[str, Any]] = []
        seen: set[int] = set()
        async with httpx.AsyncClient(timeout=60.0, headers=HEADERS) as client:
            state = (await self._states(client)).get(country)
            if state is None:
                logger.info("Anex: %s is not sold by Anex", country)
                return []
            towns = town_slugs(filter_params.get("departure_city"), await self._towns(client))
            for town in towns:
                for first, last in departure_windows(date.today(), WINDOWS):
                    for page in range(1, MAX_PAGES + 1):
                        try:
                            resp = await client.get(
                                SEARCH_URL,
                                params=search_params(state, town, first, last, party, page),
                            )
                        except httpx.HTTPError as exc:
                            logger.error(
                                "Anex: request failed for %s/%s %s: %s", country, town, first, exc
                            )
                            break
                        if resp.status_code == 400 and "No hotel" in resp.text:
                            break  # nothing from this city in this window
                        if resp.status_code != 200:
                            logger.error(
                                "Anex: HTTP %s for %s/%s %s", resp.status_code, country, town, first
                            )
                            break
                        groups = resp.json()
                        prices = [
                            p
                            for g in (groups if isinstance(groups, list) else [])
                            if isinstance(g, dict)
                            for p in g.get("prices") or []
                            if isinstance(p, dict)
                        ]
                        asked = search_params(state, town, first, last, party, page)
                        for p in prices:
                            key = p.get("cat_Claim_Inc")
                            if key not in seen:
                                seen.add(key)
                                # What we asked for: the answer has no country name in
                                # Polish and no children's ages, only the head count.
                                p["_country"] = country
                                p["_asked_adults"] = int(asked["ADULT"])
                                p["_asked_ages"] = [
                                    int(a) for a in asked.get("AGES", "").split(",") if a
                                ]
                                p["_party"] = party.as_dict() if party else None
                                offers.append(p)
                        pages = int(prices[0].get("pages") or 0) if prices else 0
                        if not prices or page >= pages:
                            break
        logger.info(
            "Anex: %d offers for %s%s", len(offers), country, f" ({party.label()})" if party else ""
        )
        return offers

    async def _states(self, client: httpx.AsyncClient) -> dict[str, int]:
        from app.core.countries import normalize_country_name

        global _states_cache
        if _states_cache and time.monotonic() - _states_cache[0] < _CACHE_TTL:
            return _states_cache[1]
        try:
            resp = await client.get(f"{API_URL}/search/States")
            resp.raise_for_status()
            states = {
                normalize_country_name(s["stateName"]): int(s["state"])
                for s in resp.json()
                if isinstance(s, dict) and s.get("stateName") and s.get("state") is not None
            }
        except Exception as exc:
            logger.error("Anex: country list failed: %s", exc)
            return _states_cache[1] if _states_cache else {}
        _states_cache = (time.monotonic(), states)
        return states

    async def _towns(self, client: httpx.AsyncClient) -> dict[str, str]:
        global _towns_cache
        if _towns_cache and time.monotonic() - _towns_cache[0] < _CACHE_TTL:
            return _towns_cache[1]
        try:
            resp = await client.get(
                f"{API_URL}/samo/searchtour/TownFroms",
                params={"STATEFROM": "51", "SEARCH_MODE": "b2c"},
            )
            resp.raise_for_status()
            towns = {
                str(t["townName"]): str(t["secondLevel"])
                for t in resp.json()
                if isinstance(t, dict) and t.get("townName") and t.get("secondLevel")
            }
        except Exception as exc:
            logger.error("Anex: departure city list failed: %s", exc)
            return _towns_cache[1] if _towns_cache else {}
        _towns_cache = (time.monotonic(), towns)
        return towns
