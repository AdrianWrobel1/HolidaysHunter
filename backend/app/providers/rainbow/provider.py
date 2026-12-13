import json
import logging
import re
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.party import ADULT_BIRTH_DATE, Party
from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)

RAINBOW_PAGE_URL = "https://r.pl/szukaj"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/121.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}


_NUXT_DATA_RE = re.compile(
    r'<script[^>]*id=["\']__NUXT_DATA__["\'][^>]*>(.*?)</script>', re.DOTALL
)
_DEVALUE_WRAPPERS = {"Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef"}


def _devalue_unflatten(table: list[Any]) -> Any:
    """Rebuild the object graph from Nuxt's devalue payload (a flat array of indexed nodes)."""
    cache: dict[int, Any] = {}

    def hydrate(index: int) -> Any:
        if index < 0:  # devalue sentinels: -1 undefined, -2 hole, -3 NaN, ...
            return None
        if index in cache:
            return cache[index]
        node = table[index]
        if isinstance(node, list):
            if node and isinstance(node[0], str):
                tag = node[0]
                if tag in _DEVALUE_WRAPPERS:
                    value = hydrate(node[1]) if len(node) > 1 else None
                    cache[index] = value
                    return value
                if tag == "Date":
                    return node[1]
                if tag in ("Set", "null", "Map", "Object", "BigInt", "RegExp", "Error", "NuxtError"):
                    return None
            out: list[Any] = []
            cache[index] = out
            out.extend(hydrate(x) if isinstance(x, int) else x for x in node)
            return out
        if isinstance(node, dict):
            obj: dict[str, Any] = {}
            cache[index] = obj
            for key, x in node.items():
                obj[key] = hydrate(x) if isinstance(x, int) and not isinstance(x, bool) else x
            return obj
        return node

    return hydrate(0)


def rainbow_party_query(party: Party) -> str:
    """Participants as r.pl writes them in its search URL: one ``dorosli`` and one ``dzieci``
    birth date per person (ISO) plus ``liczbaPokoi=1``. Checked live Dec 2026: the page's
    ``DatyUrodzenia`` then lists exactly these travellers and the price follows them."""
    params: list[tuple[str, str]] = [("dorosli", ADULT_BIRTH_DATE.isoformat())] * party.adults
    params += [("dzieci", d.isoformat()) for d in party.child_birth_dates]
    params.append(("liczbaPokoi", "1"))
    return urlencode(params)


def parse_rainbow_html(html: str) -> list[dict[str, Any]]:
    """Extract raw Rainbow offers from a search page (no network).

    r.pl renders search results with Nuxt; the full offer blocks (date, nights, departure stops,
    board, price flagged per person or per group, birth dates of travellers) are in the
    ``__NUXT_DATA__`` state under ``$sszukajBloczki``. The Schema.org ItemList on the same page
    only has name and price, so it is not enough for a package offer.
    """
    match = _NUXT_DATA_RE.search(html)
    if not match:
        logger.error("Rainbow: __NUXT_DATA__ not found in page")
        return []
    try:
        state = _devalue_unflatten(json.loads(match.group(1))).get("state", {})
    except (ValueError, AttributeError, IndexError, TypeError, RecursionError) as exc:
        logger.error("Rainbow: cannot decode __NUXT_DATA__: %s", exc)
        return []
    blocks = state.get("$sszukajBloczki")
    if not isinstance(blocks, list):
        logger.error("Rainbow: $sszukajBloczki missing in Nuxt state (keys: %s)", list(state)[:20])
        return []
    return [b for b in blocks if isinstance(b, dict) and b.get("BazoweInformacje")]


class RainbowProvider(BaseProvider):
    """Imports offers from Rainbow (r.pl) by fetching the search page and reading its Nuxt state."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers=HEADERS,
        )

    async def fetch_offers(self, filter_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Fetch raw offer blocks from a Rainbow search page."""
        from app.core.countries import get_country_slug

        country_param = filter_params.get("country") if filter_params else None
        target_slug = "hiszpania"
        if isinstance(country_param, list) and country_param:
            target_slug = get_country_slug(country_param[0])
        elif isinstance(country_param, str) and country_param:
            target_slug = get_country_slug(country_param)

        target_url = f"https://r.pl/{target_slug}"
        party = Party.from_dict((filter_params or {}).get("party"))
        if party:
            target_url += "?" + rainbow_party_query(party)
        try:
            logger.info("Rainbow: fetching HTML from %s (filters=%s)", target_url, filter_params)
            response = await self._client.get(target_url)
            response.raise_for_status()
            html = response.text
        except Exception as exc:
            logger.error("Rainbow: HTTP request failed for %s: %s", target_url, exc)
            return []

        raw_offers = parse_rainbow_html(html)
        logger.info("Rainbow: successfully extracted %d offers from __NUXT_DATA__.", len(raw_offers))
        return raw_offers

    async def close(self) -> None:
        await self._client.aclose()
