"""Client for the Aviasales Data API (Travelpayouts).

Docs: https://support.travelpayouts.com/hc/en-us/articles/203956163
Prices come from Aviasales users' searches of the last days (cache, up to ~7 days; not a
live booking quote), per one adult. Rate limit: 600 requests/minute per endpoint.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class FlightsNotConfigured(RuntimeError):
    pass


class FlightsApiError(RuntimeError):
    pass


@dataclass
class Fare:
    origin: str
    destination: str
    depart_date: date
    price: Decimal
    return_date: date | None = None
    origin_airport: str | None = None
    destination_airport: str | None = None
    airline: str | None = None
    flight_number: str | None = None
    transfers: int = 0
    return_transfers: int | None = None
    duration_minutes: int | None = None
    departure_at: datetime | None = None
    return_at: datetime | None = None
    link: str | None = None
    # Day an Aviasales user saw this price (search_date in the link): the price's real age.
    found_on: date | None = None
    # Seller shown by Aviasales (airline or agency, e.g. "Kiwi.com").
    gate: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def trip_days(self) -> int:
        if not self.return_date:
            return 0
        return max(0, (self.return_date - self.depart_date).days)

    @property
    def key(self) -> str:
        ret = self.return_date.isoformat() if self.return_date else "-"
        return f"{self.origin}-{self.destination}|{self.depart_date.isoformat()}|{ret}"


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.fromisoformat(value[:10])
        except ValueError:
            return None


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


_SEARCH_DATE = re.compile(r"[?&]search_date=(\d{2})(\d{2})(\d{4})")


def found_on_from_link(link: str | None) -> date | None:
    m = _SEARCH_DATE.search(link or "")
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def parse_ticket(item: dict[str, Any]) -> Fare | None:
    """Normalize one ticket from prices_for_dates / grouped_prices / special offers."""
    price = item.get("price", item.get("value"))
    origin = (item.get("origin") or "").upper()
    destination = (item.get("destination") or "").upper()
    departure_at = _parse_dt(item.get("departure_at") or item.get("depart_date"))
    if price is None or not origin or not destination or departure_at is None:
        return None
    try:
        price_dec = Decimal(str(price)).quantize(Decimal("0.01"))
    except Exception:
        return None
    if price_dec <= 0:
        return None
    return_at = _parse_dt(item.get("return_at") or item.get("return_date"))
    has_time = "T" in str(item.get("departure_at") or "")
    return Fare(
        origin=origin,
        destination=destination,
        depart_date=departure_at.date(),
        return_date=return_at.date() if return_at else None,
        price=price_dec,
        origin_airport=(item.get("origin_airport") or None),
        destination_airport=(item.get("destination_airport") or None),
        airline=(item.get("airline") or None),
        flight_number=str(item["flight_number"]) if item.get("flight_number") else None,
        transfers=_int(item.get("transfers", item.get("number_of_changes"))) or 0,
        return_transfers=_int(item.get("return_transfers")),
        duration_minutes=_int(item.get("duration_to") or item.get("duration")),
        departure_at=departure_at if has_time else None,
        return_at=return_at if return_at and "T" in str(item.get("return_at") or "") else None,
        link=item.get("link") or None,
        found_on=found_on_from_link(item.get("link")),
        gate=(str(item["gate"])[:60] if item.get("gate") else None),
        extra={k: item[k] for k in ("title", "origin_name", "destination_name") if item.get(k)},
    )


def booking_url(link: str | None, fare: Fare | None = None) -> str | None:
    """Full Aviasales URL with the partner marker (affiliate attribution)."""
    if not link and fare is not None:
        # Search URL format: /search/WAW1502BCN2002 1  (DDMM dates, 1 adult)
        d = fare.depart_date.strftime("%d%m")
        r = fare.return_date.strftime("%d%m") if fare.return_date else ""
        link = f"/search/{fare.origin}{d}{fare.destination}{r}1"
    if not link:
        return None
    url = link if link.startswith("http") else f"https://{settings.flights_booking_host}{link}"
    if settings.travelpayouts_marker:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{urlencode({'marker': settings.travelpayouts_marker})}"
    return url


class TravelpayoutsClient:
    def __init__(self, client: httpx.AsyncClient | None = None, token: str | None = None):
        self._token = token if token is not None else settings.travelpayouts_token
        self._client = client
        self._own = client is None

    async def __aenter__(self) -> "TravelpayoutsClient":
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=20.0, headers={"Accept-Encoding": "gzip, deflate"}
            )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._own and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self._token:
            raise FlightsNotConfigured("Brak TRAVELPAYOUTS_TOKEN")
        assert self._client is not None, "use 'async with TravelpayoutsClient()'"
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        clean.setdefault("currency", "pln")
        if settings.flights_market:
            clean.setdefault("market", settings.flights_market)
        url = f"{settings.travelpayouts_base_url.rstrip('/')}{path}"
        try:
            resp = await self._client.get(
                url, params=clean, headers={"X-Access-Token": self._token}
            )
        except httpx.HTTPError as exc:
            raise FlightsApiError(f"Brak połączenia z Aviasales: {exc}") from exc
        if resp.status_code == 401:
            raise FlightsApiError("Aviasales odrzuciło token (401). Sprawdź TRAVELPAYOUTS_TOKEN.")
        if resp.status_code == 429:
            raise FlightsApiError("Przekroczony limit zapytań Aviasales (429). Spróbuj za minutę.")
        if resp.status_code >= 400:
            raise FlightsApiError(f"Aviasales zwróciło błąd {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        if isinstance(data, dict) and data.get("success") is False:
            raise FlightsApiError(f"Aviasales: {data.get('error') or 'nieznany błąd'}")
        return data

    async def prices_for_dates(
        self,
        origin: str,
        destination: str | None = None,
        departure_at: str | None = None,
        return_at: str | None = None,
        one_way: bool = True,
        direct: bool = False,
        sorting: str = "price",
        unique: bool = False,
        limit: int = 100,
        page: int = 1,
    ) -> list[Fare]:
        """Cheapest cached tickets. Omit destination for "anywhere".

        departure_at/return_at: YYYY-MM or YYYY-MM-DD.
        """
        data = await self._get(
            "/aviasales/v3/prices_for_dates",
            {
                "origin": origin,
                "destination": destination,
                "departure_at": departure_at,
                "return_at": return_at,
                "one_way": str(one_way).lower(),
                "direct": str(direct).lower(),
                "sorting": sorting,
                "unique": str(unique).lower(),
                "limit": min(max(limit, 1), 1000),
                "page": page,
            },
        )
        return [f for f in (parse_ticket(i) for i in data.get("data") or []) if f]

    async def grouped_prices(
        self,
        origin: str,
        destination: str,
        departure_at: str,
        return_at: str | None = None,
        direct: bool = False,
        min_trip_duration: int | None = None,
        max_trip_duration: int | None = None,
        group_by: str = "departure_at",
    ) -> list[Fare]:
        """Cheapest ticket per departure day (price calendar)."""
        data = await self._get(
            "/aviasales/v3/grouped_prices",
            {
                "origin": origin,
                "destination": destination,
                "departure_at": departure_at,
                "return_at": return_at,
                "direct": str(direct).lower(),
                "min_trip_duration": min_trip_duration,
                "max_trip_duration": max_trip_duration,
                "group_by": group_by,
            },
        )
        raw = data.get("data") or {}
        items = raw.values() if isinstance(raw, dict) else raw
        return [f for f in (parse_ticket(i) for i in items if isinstance(i, dict)) if f]

    async def special_offers(self, origin: str, destination: str | None = None) -> list[Fare]:
        """Unusually low fares flagged by Aviasales."""
        data = await self._get(
            "/aviasales/v3/get_special_offers",
            {"origin": origin, "destination": destination, "locale": "pl"},
        )
        return [f for f in (parse_ticket(i) for i in data.get("data") or []) if f]
