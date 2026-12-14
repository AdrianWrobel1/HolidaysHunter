"""Grecos (grecos.pl) importer: package holidays to Greece and Cyprus.

The "Wakacje" results page loads its cards from a public JSON endpoint (checked live
Dec 2026):

    GET https://www.grecos.pl/api/sitecore/OffersList/LoadMoreOffers
        ?DateOfDeparture=YYYYMMDD&DateOfReturn=YYYYMMDD&ObjectType=H,R,AP
        &Adults=2&Children=1&Child1=YYYYMMDD

It returns every hotel once, with its cheapest term in the date range, priced for the
party (children by birth date). One window = one request, no paging.

grecos.pl serves its certificate without the intermediate CA ("home.pl OV TLS G2 R36 CA",
a Certum CA), so strict clients fail with "unable to get local issuer certificate". We add
that intermediate (downloaded from the address the certificate itself names) to the
verification store. Verification stays on; nothing is bypassed.
"""

from __future__ import annotations

import logging
import ssl
from datetime import date
from typing import Any

import certifi
import httpx

from app.core.party import Party
from app.providers.base import BaseProvider
from app.providers.common import departure_windows

logger = logging.getLogger(__name__)

BASE_URL = "https://www.grecos.pl"
OFFERS_URL = f"{BASE_URL}/api/sitecore/OffersList/LoadMoreOffers"
INTERMEDIATE_CA_URL = "http://homeplovtlsg2r36ca.repository.certum.pl/homeplovtlsg2r36ca.cer"
HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "accept": "application/json, text/plain, */*",
    "accept-language": "pl-PL,pl;q=0.9",
    "x-requested-with": "XMLHttpRequest",
    "referer": f"{BASE_URL}/wakacje",
}
# Grecos only sells these two countries; the URL path of each hotel says which.
COUNTRIES = {"Grecja": "grecja", "Cypr": "cypr"}

_ssl_context: ssl.SSLContext | None = None


async def grecos_ssl_context() -> ssl.SSLContext | bool:
    """Default CA store + Grecos' missing intermediate. Falls back to the default store."""
    global _ssl_context
    if _ssl_context is not None:
        return _ssl_context
    ctx = ssl.create_default_context(cafile=certifi.where())
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            der = (await client.get(INTERMEDIATE_CA_URL)).content
        ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(der))
    except Exception as exc:
        logger.warning("Grecos: could not load the intermediate certificate: %s", exc)
        return True
    _ssl_context = ctx
    return ctx


def party_params(party: Party | None) -> dict[str, str]:
    if party is None:
        return {"Adults": "2", "Children": "0"}
    params = {"Adults": str(party.adults), "Children": str(party.children)}
    for i, born in enumerate(party.child_birth_dates, start=1):
        params[f"Child{i}"] = born.strftime("%Y%m%d")
    return params


def offer_country_slug(raw: dict[str, Any]) -> str | None:
    """ "grecja" / "cypr" from "/wakacje/grecja/hotel-evi?offercode="."""
    parts = str(raw.get("Hotel_OfferUrlWithOfferCode") or "").split("/")
    return parts[2] if len(parts) > 2 and parts[1] == "wakacje" else None


class GrecosProvider(BaseProvider):
    async def fetch_offers(
        self, filter_params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        from app.core.countries import normalize_country_name

        filter_params = filter_params or {}
        country_param = filter_params.get("country")
        country = (
            country_param[0] if isinstance(country_param, list) and country_param else country_param
        )
        slug = COUNTRIES.get(normalize_country_name(str(country))) if country else None
        if slug is None:
            return []  # Grecos has nothing outside Greece and Cyprus
        party = Party.from_dict(filter_params.get("party"))
        offers: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        async with httpx.AsyncClient(
            timeout=60.0, headers=HEADERS, verify=await grecos_ssl_context()
        ) as client:
            for first, last in departure_windows(date.today()):
                params = {
                    "DateOfDeparture": first.strftime("%Y%m%d"),
                    "DateOfReturn": last.strftime("%Y%m%d"),
                    "ObjectType": "H,R,AP",
                    "pageFrom": "0",
                    **party_params(party),
                }
                try:
                    resp = await client.get(OFFERS_URL, params=params)
                except httpx.HTTPError as exc:
                    logger.error("Grecos: request failed for %s: %s", first, exc)
                    continue
                if resp.status_code != 200:
                    logger.error("Grecos: HTTP %s for %s", resp.status_code, first)
                    continue
                batch = resp.json()
                for raw in batch if isinstance(batch, list) else []:
                    if not isinstance(raw, dict) or offer_country_slug(raw) != slug:
                        continue
                    key = (
                        str(raw.get("Merlin_HotelCode")),
                        str(raw.get("Merlin_ParsedStartFullDate")),
                    )
                    if key not in seen:
                        seen.add(key)
                        offers.append(raw)
        logger.info(
            "Grecos: %d offers for %s%s",
            len(offers),
            country,
            f" ({party.label()})" if party else "",
        )
        return offers
