"""Fake Open-Meteo / NBP responses for enrichment tests (no network)."""

import math
from datetime import date, datetime, timedelta

import httpx


def seasonal(day: date, low: float, high: float) -> float:
    """Smooth yearly curve: coldest mid-January, warmest mid-July."""
    phase = (day.timetuple().tm_yday - 196) / 365.25 * 2 * math.pi
    return round(low + (high - low) * (1 + math.cos(phase)) / 2, 2)


def _days(start: str, end: str):
    d, last = date.fromisoformat(start), date.fromisoformat(end)
    while d <= last:
        yield d
        d += timedelta(days=1)


class FakeWeb:
    def __init__(self, *, marine_ok: bool = True, nbp_ok: bool = True):
        self.marine_ok = marine_ok
        self.nbp_ok = nbp_ok
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        params = dict(request.url.params)
        self.calls.append(host)
        if host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [
                {"name": params["name"], "latitude": 10.0, "longitude": 20.0, "country_code": "XX"},
                {"name": params["name"], "latitude": 36.1, "longitude": 28.0, "country_code": "GR"},
            ]})
        if host == "archive-api.open-meteo.com":
            days = list(_days(params["start_date"], params["end_date"]))
            return httpx.Response(200, json={"daily": {
                "time": [d.isoformat() for d in days],
                "temperature_2m_max": [seasonal(d, 15, 31) for d in days],
                "temperature_2m_min": [seasonal(d, 8, 22) for d in days],
                "precipitation_sum": [3.0 if d.day % 10 == 0 else 0.0 for d in days],
                "sunshine_duration": [36000.0 for _ in days],
            }})
        if host == "marine-api.open-meteo.com":
            if not self.marine_ok:
                return httpx.Response(400, json={"error": True, "reason": "no sea"})
            if "start_date" in params:
                days = list(_days(params["start_date"], params["end_date"]))
            else:
                days = list(_days(date.today().isoformat(), (date.today() + timedelta(days=7)).isoformat()))
            times, values = [], []
            for d in days:
                for h in (0, 12):
                    times.append(datetime(d.year, d.month, d.day, h).strftime("%Y-%m-%dT%H:%M"))
                    values.append(seasonal(d, 17, 27))
            return httpx.Response(200, json={"hourly": {"time": times, "sea_surface_temperature": values}})
        if host == "api.open-meteo.com":
            days = [date.today() + timedelta(days=i) for i in range(16)]
            return httpx.Response(200, json={"daily": {
                "time": [d.isoformat() for d in days],
                "temperature_2m_max": [40.0] * 16,
                "temperature_2m_min": [25.0] * 16,
                "precipitation_sum": [0.0] * 16,
                "sunshine_duration": [43200.0] * 16,
                "precipitation_probability_max": [10] * 16,
            }})
        if host == "api.nbp.pl":
            if not self.nbp_ok:
                return httpx.Response(503)
            code = request.url.path.rstrip("/").split("/")[-1]
            mid = {"eur": 4.2, "usd": 3.6}[code]
            return httpx.Response(200, json={"rates": [{"mid": mid, "effectiveDate": "2026-12-10"}]})
        return httpx.Response(404)

    def client(self, **kwargs) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return _RealAsyncClient(transport=httpx.MockTransport(self.handler), **kwargs)


_RealAsyncClient = httpx.AsyncClient
