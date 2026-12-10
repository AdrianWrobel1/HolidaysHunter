import json
import logging
import re
from typing import Any

import httpx

from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)

WAKACJE_PL_PAGE_URL = "https://www.wakacje.pl/wczasy/"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/121.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}


_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
_CARD_HREF_RE = re.compile(r'href=["\']((?:https://www\.wakacje\.pl)?/oferty/[^"\']+)["\']')


def parse_wakacje_html(html: str) -> list[dict[str, Any]]:
    """Extract raw Wakacje.pl offers from a search page (no network).

    The page's ``__NEXT_DATA__`` holds the search result list (``storeOffers.offers.data``) and
    the search request (``searchObj``) with the room set-up and whether prices are totals.
    Each offer gets:
    - ``_search``: ``{"adults", "children", "total_price"}`` taken from that request,
    - ``_href``: the card link the page renders for this offer (keeps date/airport/board).
    """
    match = _NEXT_DATA_RE.search(html)
    if not match:
        logger.error("Wakacje.pl: __NEXT_DATA__ not found in page")
        return []
    try:
        store = json.loads(match.group(1))["props"]["stores"]["storeOffers"]["offers"]
    except (ValueError, KeyError, TypeError) as exc:
        logger.error("Wakacje.pl: offers store missing in __NEXT_DATA__: %s", exc)
        return []

    search: dict[str, Any] = {}
    try:
        query = store["searchObj"][0]["params"]["query"]
        rooms = query.get("rooms") or []
        search = {
            "adults": sum(int(r.get("adult") or 0) for r in rooms),
            "children": sum(int(r.get("kid") or 0) for r in rooms),
            "total_price": bool(query.get("totalPrice")) and not query.get("pricePerPerson"),
        }
    except (KeyError, IndexError, TypeError, ValueError):
        logger.warning("Wakacje.pl: search parameters missing; prices cannot be interpreted")

    hrefs: dict[str, str] = {}
    for href in _CARD_HREF_RE.findall(html):
        href = href.replace("&amp;", "&")
        id_match = re.search(r"-(\d+)\.html", href)
        if id_match:
            full = href if href.startswith("http") else f"https://www.wakacje.pl{href}"
            hrefs.setdefault(id_match.group(1), full)

    offers: list[dict[str, Any]] = []
    for item in store.get("data") or []:
        if not isinstance(item, dict):
            continue
        offers.append({**item, "_search": search, "_href": hrefs.get(str(item.get("id")))})
    return offers


class WakacjePlProvider(BaseProvider):
    """Imports offers from Wakacje.pl by fetching the search page and reading its Next.js state."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers=HEADERS,
        )

    async def fetch_offers(self, filter_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Fetch raw offer data from Wakacje.pl HTML."""
        from app.core.countries import get_country_slug

        country_param = filter_params.get("country") if filter_params else None
        target_slug = "hiszpania"
        if isinstance(country_param, list) and country_param:
            target_slug = get_country_slug(country_param[0])
        elif isinstance(country_param, str) and country_param:
            target_slug = get_country_slug(country_param)

        target_url = f"https://www.wakacje.pl/wczasy/{target_slug}/"
        try:
            logger.info("Wakacje.pl: fetching HTML from %s (filters=%s)", target_url, filter_params)
            response = await self._client.get(target_url)
            response.raise_for_status()
            html = response.text
        except Exception as exc:
            logger.error("Wakacje.pl: HTTP request failed for %s: %s", target_url, exc)
            return []

        raw_offers = parse_wakacje_html(html)
        logger.info("Wakacje.pl: successfully extracted %d offers from __NEXT_DATA__.", len(raw_offers))
        return raw_offers

    async def close(self) -> None:
        await self._client.aclose()
