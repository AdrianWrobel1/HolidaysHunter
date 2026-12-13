"""Read one offer page from the agency (best effort).

The importers read search pages; an offer page uses the same frameworks (Next.js
``__NEXT_DATA__`` on ITAKA/TUI/Wakacje.pl, Nuxt ``__NUXT_DATA__`` on Rainbow), so we walk
its state for objects the provider's own normalizer accepts and keep the one that matches
the link. That gives a full, trusted NormalizedOffer. If nothing matches we fall back to
the page's schema.org JSON-LD price, which is shown but never alerted on (we can't tell if
it is per person or for everyone).

Offer pages were not available to test against when this was written (the agencies block
the cloud we develop in), so every step fails soft and says why.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.core.airports import canonical_airport
from app.linkwatch.links import OfferLink, parse_offer_link
from app.models.enums import Provider
from app.providers.schemas import NormalizedOffer

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}

_NEXT_RE = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
_LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.DOTALL)
_TITLE_RE = re.compile(r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', re.I)
_GONE_RE = re.compile(
    r"(oferta (jest )?(już )?niedostępna|oferta wygasła|brak wolnych miejsc|nie znaleźliśmy tej oferty)",
    re.I,
)

MAX_CANDIDATES = 400

# keys that mark a raw offer object of each provider (same idea as the ITAKA discovery)
SIGNATURES: dict[Provider, set[str]] = {
    Provider.ITAKA: {"supplierObjectId", "participantGroups", "rateId", "segments", "offerId"},
    Provider.TUI: {"offerCode", "offerId", "hotelCode", "departureDate", "boardType"},
    Provider.RAINBOW: {"BazoweInformacje"},
    Provider.WAKACJE_PL: {"departureDate", "returnDate", "durationNights", "price"},
}


@dataclass
class PageResult:
    ok: bool
    offer: NormalizedOffer | None = None  # full, trusted read
    price_hint: Decimal | None = None  # JSON-LD price, basis unknown
    title: str | None = None
    available: bool | None = None
    reason: str | None = None
    candidates: int = 0
    notes: list[str] = field(default_factory=list)


def _walk(obj: Any, depth: int = 0):
    if depth > 14:
        return
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, depth + 1)


def _state(html: str, provider: Provider) -> Any:
    if provider == Provider.RAINBOW:
        from app.providers.rainbow.provider import _NUXT_DATA_RE, _devalue_unflatten

        m = _NUXT_DATA_RE.search(html)
        if not m:
            return None
        try:
            return _devalue_unflatten(json.loads(m.group(1)))
        except (ValueError, TypeError, IndexError, RecursionError):
            return None
    m = _NEXT_RE.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def _search_page_raw(html: str, provider: Provider) -> list[dict]:
    """The importers' own parsers, in case the page carries a result list."""
    try:
        if provider == Provider.ITAKA:
            from app.providers.itaka.provider import parse_itaka_html

            return parse_itaka_html(html)
        if provider == Provider.TUI:
            from app.providers.tui.provider import parse_tui_html

            return parse_tui_html(html)
        if provider == Provider.RAINBOW:
            from app.providers.rainbow.provider import parse_rainbow_html

            return parse_rainbow_html(html)
        if provider == Provider.WAKACJE_PL:
            from app.providers.wakacje_pl.provider import parse_wakacje_html

            return parse_wakacje_html(html)
    except Exception:  # noqa: BLE001 - offer pages are not search pages; that's expected
        return []
    return []


def _candidates(html: str, link: OfferLink) -> list[dict]:
    out = list(_search_page_raw(html, link.provider))
    state = _state(html, link.provider)
    sig = SIGNATURES[link.provider]
    if state is not None:
        for d in _walk(state):
            if len(out) >= MAX_CANDIDATES:
                break
            if len(sig.intersection(d.keys())) >= (1 if link.provider in (Provider.ITAKA, Provider.RAINBOW) else 3):
                out.append(d)
    if link.provider == Provider.WAKACJE_PL:
        # the price basis (per person / total) comes only from the page's own search set-up
        # (parse_wakacje_html adds it as _search); without it the normalizer rejects the offer
        # and we fall back to an untrusted hint instead of guessing
        # a card without its own link gets the pasted URL only when its hotel id is the link's
        # (otherwise the URL would hand another hotel the link's identity)
        out = [
            {**d, "_href": link.url}
            if not d.get("_href") and link.hotel_code and str(d.get("id")) == link.hotel_code
            else d
            for d in out
        ]
    return out


def match_score(o: NormalizedOffer, link: OfferLink) -> int:
    """How well a normalized offer fits the link; -1 = contradicts it."""
    if link.external_id and o.external_id == link.external_id:
        return 100
    # pages can carry other hotels (recommendations): require the same offer or hotel first
    score = 0
    if link.url_key and o.offer_url and any(k in o.offer_url for k in link.url_key_variants()):
        score += 50
    if link.external_id_prefix and o.external_id.startswith(link.external_id_prefix):
        score += 40
    fragment = link.hotel_url_fragment()
    if fragment and o.offer_url and fragment in o.offer_url:
        score += 20
    if score == 0:
        return -1
    if (
        link.provider == Provider.WAKACJE_PL
        and link.hotel_code
        and not o.external_id.startswith(f"wak:{link.hotel_code}:")
    ):
        return -1  # Wakacje.pl ids carry the hotel id: another hotel can't be this offer
    if link.departure_date:
        if o.departure_date != link.departure_date:
            return -1
        score += 10
    if link.nights:
        if o.duration_nights != link.nights:
            return -1
        score += 5
    if link.airport:
        if canonical_airport(o.departure_city) != link.airport:
            return -1
        score += 5
    if link.meal_type:
        if str(o.meal_type) != link.meal_type:
            return -1
        score += 2
    # a price for another party is another offer
    if link.adults and o.adults != link.adults:
        return -1
    if link.children is not None and o.children != link.children:
        return -1
    return score


def _ld_price(html: str) -> tuple[Decimal | None, str | None]:
    for block in _LD_RE.findall(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for d in _walk(data):
            offers = d.get("offers")
            for off in offers if isinstance(offers, list) else [offers]:
                if not isinstance(off, dict):
                    continue
                raw = off.get("price") or off.get("lowPrice")
                if raw is None:
                    continue
                try:
                    price = Decimal(str(raw).replace(" ", "").replace(",", "."))
                except InvalidOperation:
                    continue
                if price > 0 and (off.get("priceCurrency") in (None, "PLN")):
                    return price, d.get("name")
    return None, None


def parse_offer_page(html: str, link: OfferLink) -> PageResult:
    from app.providers.registry import get_provider_entry

    normalizer = get_provider_entry(link.provider).create_normalizer()
    cands = _candidates(html, link)
    best: tuple[int, NormalizedOffer] | None = None
    root = logging.getLogger("app.providers")
    level = root.level
    root.setLevel(logging.ERROR)  # rejected candidates are expected noise here
    try:
        for raw in cands:
            try:
                o = normalizer.normalize(raw)
            except Exception:  # noqa: BLE001
                continue
            if o is None:
                continue
            s = match_score(o, link)
            if s > 0 and (best is None or s > best[0] or (s == best[0] and o.price_per_person < best[1].price_per_person)):
                best = (s, o)
    finally:
        root.setLevel(level)

    title_m = _TITLE_RE.search(html)
    title = title_m.group(1) if title_m else None
    if best:
        return PageResult(True, offer=best[1], title=best[1].title, available=True, candidates=len(cands))
    price, ld_name = _ld_price(html)
    gone = bool(_GONE_RE.search(html))
    if price:
        return PageResult(
            True, price_hint=price, title=ld_name or title, available=not gone, candidates=len(cands),
            notes=["Cena ze strony biura (dane schema.org); nie wiemy, czy za osobę, czy za wszystkich."],
        )
    if gone:
        return PageResult(True, title=title, available=False, reason="Biuro pokazuje ofertę jako niedostępną.")
    return PageResult(False, title=title, reason="Nie udało się odczytać ceny ze strony oferty.", candidates=len(cands))


async def _agency_only(request: httpx.Request) -> None:
    """Every request, redirects included, must go to an agency site (no internal addresses)."""
    from app.linkwatch.links import provider_for

    if request.url.scheme not in ("http", "https") or provider_for(request.url.host or "") is None:
        raise httpx.UnsupportedProtocol(f"refused non-agency host {request.url.host!r}")


async def fetch_html(url: str, client: httpx.AsyncClient | None = None) -> str:
    own = client is None
    client = client or httpx.AsyncClient(
        timeout=30.0, follow_redirects=True, max_redirects=5, headers=HEADERS,
        event_hooks={"request": [_agency_only]},
    )
    try:
        r = await client.get(url)
        r.raise_for_status()
        return r.text
    finally:
        if own:
            await client.aclose()


async def read_offer_page(link: OfferLink, client: httpx.AsyncClient | None = None) -> PageResult:
    try:
        html = await fetch_html(link.url, client)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in (404, 410):
            return PageResult(True, available=False, reason=f"Strona oferty zwraca {code}: oferta zniknęła.")
        return PageResult(False, reason=f"Biuro odpowiedziało błędem {code}.")
    except httpx.HTTPError as exc:
        return PageResult(False, reason=f"Nie udało się połączyć z biurem ({type(exc).__name__}).")
    return parse_offer_page(html, link)


async def fetch_offer_page(offer_url: str, client: httpx.AsyncClient | None = None) -> NormalizedOffer | None:
    """One offer, read from its own page. None when the page can't be read with confidence.

    Meant for re-checking a single offer (price verification) as well as pasted links.
    """
    try:
        link = parse_offer_link(offer_url)
    except ValueError:
        return None
    result = await read_offer_page(link, client)
    return result.offer
