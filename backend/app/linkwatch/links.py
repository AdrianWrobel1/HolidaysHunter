"""Read what an agency offer link says about the trip, without any network.

Each agency packs the offer into its URL differently (checked on the links their own
search pages render, backend/analysis_results/*/page.html):

* ITAKA  ``/wczasy/<kraj>/<region>/<hotel-slug>,<HOTELCODE>/?id=<base64 protobuf>``
  The ``id`` (URL-encoded twice) is our ``external_id``. The protobuf holds the hotel code
  (field 4), departure/return as Unix timestamps (8/9), adults (10), airport code (12).
* TUI    ``/wypoczynek/<kraj>/<region>/<hotel-slug>-<hotelcode>/OfferCodeWS/<code>``
  The code is our ``external_id``: ``WROBOJ 20260908 0205 20260908 20260915 0540 L07 ...``
  = from, to, departure date + time, arrival date, return date + time, nights.
* Rainbow ``/<trip-slug>/<hotel-slug>?unikalnyKluczOferty=<key>&wiek=<birth date>...``
  The key is in every offer_url we store; each ``wiek`` is one traveller's birth date.
* Wakacje.pl ``/oferty/<kraj>/.../<hotel-slug>-<hotelid>.html?od-2027-10-20,7-dni,all-inclusive,z-bydgoszczy``
  Our ``external_id`` starts with ``wak:<hotelid>:<date>:<nights>n:``.
"""

from __future__ import annotations

import base64
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from app.core.airports import canonical_airport
from app.models.enums import Provider

HOSTS: dict[str, Provider] = {
    "itaka.pl": Provider.ITAKA,
    "tui.pl": Provider.TUI,
    "r.pl": Provider.RAINBOW,
    "rainbowtours.pl": Provider.RAINBOW,
    "wakacje.pl": Provider.WAKACJE_PL,
}

WAKACJE_FROM: dict[str, str] = {
    "z-warszawy": "Warszawa", "z-modlina": "Warszawa-Modlin", "z-katowic": "Katowice",
    "z-krakowa": "Kraków", "z-gdanska": "Gdańsk", "z-wroclawia": "Wrocław",
    "z-poznania": "Poznań", "z-lodzi": "Łódź", "z-rzeszowa": "Rzeszów", "z-lublina": "Lublin",
    "z-bydgoszczy": "Bydgoszcz", "z-szczecina": "Szczecin", "z-olsztyna": "Olsztyn-Mazury",
    "z-radomia": "Radom", "z-zielonej-gory": "Zielona Góra",
}

WAKACJE_MEALS: dict[str, str] = {
    "all-inclusive": "all_inclusive", "ultra-all-inclusive": "all_inclusive",
    "pelne-wyzywienie": "full_board", "2-posilki": "half_board", "sniadania": "bed_and_breakfast",
    "bez-wyzywienia": "self_catering",
}


# IATA codes canonical_airport doesn't know as words
IATA: dict[str, str] = {
    "WMI": "Warszawa-Modlin", "LCJ": "Łódź", "LUZ": "Lublin", "SZY": "Olsztyn-Mazury",
    "RDO": "Radom", "IEG": "Zielona Góra",
}


def airport_from_code(code: str | None) -> str | None:
    if not code:
        return None
    code = code.strip().upper()
    return IATA.get(code) or canonical_airport(code)


class LinkError(ValueError):
    """The text is not an offer link we can read. Message is shown to the person."""


@dataclass
class OfferLink:
    provider: Provider
    url: str
    # exact identity: equals Offer.external_id (ITAKA, TUI)
    external_id: str | None = None
    # unique text that appears in our stored Offer.offer_url (Rainbow key, Wakacje hotel id)
    url_key: str | None = None
    # external_id prefix (Wakacje.pl)
    external_id_prefix: str | None = None
    hotel_code: str | None = None
    hotel_slug: str | None = None
    country_slug: str | None = None
    departure_date: date | None = None
    return_date: date | None = None
    nights: int | None = None
    airport: str | None = None  # canonical name ("Katowice")
    meal_type: str | None = None
    adults: int | None = None
    children: int | None = None
    child_ages: list[int] = field(default_factory=list)

    def url_key_variants(self) -> list[str]:
        """The key as it may appear inside a stored offer_url (raw or URL-encoded)."""
        if not self.url_key:
            return []
        return list(dict.fromkeys([self.url_key, quote(self.url_key, safe="")]))

    def hotel_url_fragment(self) -> str | None:
        """Text that identifies the hotel inside a stored offer_url of the same agency."""
        if not self.hotel_slug:
            return None
        if self.provider == Provider.ITAKA and self.hotel_code:
            return f"/{self.hotel_slug},{self.hotel_code}"
        if self.provider == Provider.TUI and self.hotel_code:
            return f"/{self.hotel_slug}-{self.hotel_code.lower()}/"
        if self.provider == Provider.WAKACJE_PL and self.hotel_code:
            return f"/{self.hotel_slug}-{self.hotel_code}.html"
        if self.provider == Provider.RAINBOW:
            return f"/{self.hotel_slug}?"
        return None

    @property
    def is_specific(self) -> bool:
        """Points at one trip (date), not just a hotel."""
        return bool(self.external_id or (self.url_key and self.provider == Provider.RAINBOW) or self.departure_date)

    def describe(self) -> dict[str, Any]:
        d = asdict(self)
        d["provider"] = self.provider.value
        for k in ("departure_date", "return_date"):
            d[k] = d[k].isoformat() if d[k] else None
        return d


def _clean_url(text: str) -> str:
    text = (text or "").strip()
    m = re.search(r"https?://\S+", text)  # people paste "Zobacz tę ofertę: https://..."
    if m:
        text = m.group(0)
    elif re.match(r"^(www\.)?[a-z0-9.-]+\.pl/", text, re.I):
        text = "https://" + text
    return text.rstrip(").,;")


def provider_for(host: str) -> Provider | None:
    host = host.lower().split(":")[0]
    for domain, provider in HOSTS.items():
        if host == domain or host.endswith("." + domain):
            return provider
    return None


def parse_offer_link(text: str) -> OfferLink:
    url = _clean_url(text)
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise LinkError("To nie wygląda na link. Wklej cały adres oferty, zaczynający się od https://")
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.username or parts.password or port not in (None, 80, 443):
        raise LinkError("To nie wygląda na link do biura podróży.")
    provider = provider_for(parts.hostname)
    if provider is None:
        raise LinkError("Obsługujemy linki z ITAKA, TUI, Rainbow (r.pl) i Wakacje.pl.")
    parser = {
        Provider.ITAKA: _itaka,
        Provider.TUI: _tui,
        Provider.RAINBOW: _rainbow,
        Provider.WAKACJE_PL: _wakacje,
    }[provider]
    link = parser(OfferLink(provider=provider, url=url), parts)
    if not (link.external_id or link.url_key or link.hotel_code or link.hotel_slug):
        raise LinkError("Ten link nie prowadzi do konkretnej oferty ani hotelu. Otwórz ofertę i skopiuj adres z paska.")
    return link


# --- ITAKA ------------------------------------------------------------------------------------


def _varint(b: bytes, i: int) -> tuple[int, int]:
    out = shift = 0
    while True:
        if i >= len(b):
            raise ValueError("truncated varint")
        x = b[i]
        i += 1
        out |= (x & 0x7F) << shift
        shift += 7
        if x < 0x80:
            return out, i


def _protobuf(b: bytes) -> dict[int, list[Any]]:
    """Minimal protobuf reader: field number -> values (ints or raw bytes)."""
    out: dict[int, list[Any]] = {}
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        fnum, wtype = key >> 3, key & 7
        if wtype == 0:
            v, i = _varint(b, i)
        elif wtype == 2:
            n, i = _varint(b, i)
            v = b[i : i + n]
            i += n
        elif wtype == 1:
            v, i = b[i : i + 8], i + 8
        elif wtype == 5:
            v, i = b[i : i + 4], i + 4
        else:
            raise ValueError(f"wire type {wtype}")
        out.setdefault(fnum, []).append(v)
    return out


def _pb_str(fields: dict[int, list[Any]], num: int) -> str | None:
    v = (fields.get(num) or [None])[0]
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else None


def _pb_nested(fields: dict[int, list[Any]], num: int) -> dict[int, list[Any]]:
    v = (fields.get(num) or [None])[0]
    if not isinstance(v, bytes):
        return {}
    try:
        return _protobuf(v)
    except ValueError:
        return {}


def _pb_date(fields: dict[int, list[Any]], num: int) -> date | None:
    ts = (_pb_nested(fields, num).get(1) or [None])[0]
    if not isinstance(ts, int) or ts <= 0:
        return None
    # Midnight Polish time stored as UTC: +12 h keeps the calendar day either way.
    return (datetime.fromtimestamp(ts, UTC) + timedelta(hours=12)).date()


def decode_itaka_id(offer_id: str) -> dict[str, Any]:
    try:
        raw = base64.b64decode(offer_id + "=" * (-len(offer_id) % 4))
        f = _protobuf(raw)
    except (ValueError, TypeError):
        return {}
    adults = (f.get(10) or [None])[0]
    return {
        "hotel_code": _pb_str(f, 4),
        "departure_date": _pb_date(f, 8),
        "return_date": _pb_date(f, 9),
        "adults": adults if isinstance(adults, int) else None,
        "airport_code": _pb_str(_pb_nested(f, 12), 1) if 12 in f else None,
    }


def _itaka(link: OfferLink, parts) -> OfferLink:
    path = [p for p in parts.path.split("/") if p]
    # /wczasy/egipt/marsa-alam/hotel-slug,CODE/
    if path and "," in path[-1]:
        slug, code = path[-1].rsplit(",", 1)
        link.hotel_slug, link.hotel_code = slug, code.upper()
    if len(path) >= 2 and path[0] in ("wczasy", "wakacje", "last-minute", "wycieczki"):
        link.country_slug = path[1]
    qs = parse_qs(parts.query)
    if qs.get("id"):
        offer_id = qs["id"][0]
        for _ in range(3):  # the site encodes it twice
            decoded = unquote(offer_id)
            if decoded == offer_id:
                break
            offer_id = decoded
        link.external_id = offer_id
        info = decode_itaka_id(offer_id)
        link.hotel_code = link.hotel_code or info.get("hotel_code")
        link.departure_date = info.get("departure_date")
        link.return_date = info.get("return_date")
        if link.departure_date and link.return_date:
            link.nights = (link.return_date - link.departure_date).days
        link.adults = info.get("adults")
        if info.get("airport_code"):
            link.airport = airport_from_code(info["airport_code"])
    return link


# --- TUI --------------------------------------------------------------------------------------

_TUI_CODE = re.compile(r"^([A-Z]{3})([A-Z]{3})(\d{8})(\d{4})(\d{8})(\d{8})(\d{4})L(\d{2})")


def _ymd(s: str) -> date | None:
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def _tui(link: OfferLink, parts) -> OfferLink:
    path = [p for p in parts.path.split("/") if p]
    if len(path) >= 2 and path[0] in ("wypoczynek", "wycieczki", "last-minute"):
        link.country_slug = path[1]
    for i, p in enumerate(path):
        if p.lower() == "offercodews" and i + 1 < len(path):
            link.external_id = path[i + 1]
        m = re.match(r"^(.+)-([a-z]{3}\d+)$", p)
        if m and i >= 2:
            link.hotel_slug, link.hotel_code = m.group(1), m.group(2).upper()
    if link.external_id and (m := _TUI_CODE.match(link.external_id)):
        link.airport = airport_from_code(m.group(1))
        link.departure_date = _ymd(m.group(3))
        link.return_date = _ymd(m.group(6))
        link.nights = int(m.group(8))
    return link


# --- Rainbow ----------------------------------------------------------------------------------


def _age(birth: date, on: date) -> int:
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def _rainbow(link: OfferLink, parts) -> OfferLink:
    path = [p for p in parts.path.split("/") if p]
    if len(path) >= 2:
        link.hotel_slug = path[1]
    elif path:
        link.hotel_slug = path[0]
    qs = parse_qs(parts.query)
    if qs.get("unikalnyKluczOferty"):
        link.url_key = qs["unikalnyKluczOferty"][0]
    ages: list[int] = []
    on = date.today()
    for raw in qs.get("wiek", []):
        try:
            ages.append(_age(date.fromisoformat(raw[:10]), on))
        except ValueError:
            continue
    if ages:
        link.adults = sum(1 for a in ages if a >= 18)
        link.child_ages = sorted(a for a in ages if a < 18)
        link.children = len(link.child_ages)
    return link


# --- Wakacje.pl -------------------------------------------------------------------------------


def _wakacje(link: OfferLink, parts) -> OfferLink:
    path = [p for p in parts.path.split("/") if p]
    if len(path) >= 2 and path[0] == "oferty":
        link.country_slug = path[1]
    if path and (m := re.match(r"^(.+)-(\d+)\.html$", path[-1])):
        link.hotel_slug, link.hotel_code = m.group(1), m.group(2)
        link.url_key = f"-{m.group(2)}.html"
    tokens = [t for t in unquote(parts.query).split(",") if t]
    for t in tokens:
        if t.startswith("od-"):
            try:
                link.departure_date = date.fromisoformat(t[3:13])
            except ValueError:
                pass
        elif m := re.match(r"^(\d+)-dni$", t):
            link.nights = int(m.group(1))
        elif t in WAKACJE_FROM:
            link.airport = WAKACJE_FROM[t]
        elif t in WAKACJE_MEALS:
            link.meal_type = WAKACJE_MEALS[t]
    if link.departure_date and link.nights:
        link.return_date = link.departure_date + timedelta(days=link.nights)
    if link.hotel_code:
        link.external_id_prefix = f"wak:{link.hotel_code}:"
        if link.departure_date and link.nights:
            link.external_id_prefix += f"{link.departure_date.isoformat()}:{link.nights}n:"
    return link
