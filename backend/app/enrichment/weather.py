"""Weather and sea temperature for an offer's destination and dates (Open-Meteo, free, no key).

Trips more than ~2 weeks away get climate normals: the same calendar days averaged over the last
five years of ERA5 reanalysis (air) and the last three years of Open-Meteo marine data (sea
surface), smoothed over a +-3 day window. Trips within the forecast range get the real forecast,
with normals filling the days the forecast does not reach. Every result says which it is.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import mean

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.locations import Location
from app.enrichment.store import upsert
from app.models.enrichment import ClimateNormals

logger = logging.getLogger(__name__)

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

AIR_YEARS = 5
SEA_YEARS = 3
SMOOTH_DAYS = 3
FORECAST_DAYS = 16
MARINE_FORECAST_DAYS = 8
NORMALS_MAX_AGE = timedelta(days=365)
RAINY_DAY_MM = 1.0
REF_YEAR = 2024  # leap year, so 29 Feb has a slot

DAILY_VARS = "temperature_2m_max,temperature_2m_min,precipitation_sum,sunshine_duration"


class WeatherUnavailable(Exception):
    """Open-Meteo could not be reached or returned no usable data."""


def grid_key(lat: float, lon: float) -> str:
    """Round to the ~25 km ERA5 grid so nearby destinations share one cache row."""
    return f"{round(lat * 4) / 4:.2f},{round(lon * 4) / 4:.2f}"


def _ref_index(day: date) -> int:
    return (day.replace(year=REF_YEAR) - date(REF_YEAR, 1, 1)).days


def _mmdd(index: int) -> str:
    return (date(REF_YEAR, 1, 1) + timedelta(days=index)).strftime("%m-%d")


def _smooth(samples: dict[int, list[float]]) -> dict[int, float]:
    out: dict[int, float] = {}
    for i in range(366):
        window = [
            v
            for k in range(i - SMOOTH_DAYS, i + SMOOTH_DAYS + 1)
            for v in samples.get(k % 366, [])
        ]
        if window:
            out[i] = round(mean(window), 2)
    return out


def compute_normals(archive: dict, marine: dict | None) -> dict:
    """Day-of-year normals from raw Open-Meteo responses (pure function, easy to test)."""
    daily = archive.get("daily") or {}
    times = daily.get("time") or []
    tmax_s: dict[int, list[float]] = defaultdict(list)
    tmin_s: dict[int, list[float]] = defaultdict(list)
    rain_s: dict[int, list[float]] = defaultdict(list)
    wet_s: dict[int, list[float]] = defaultdict(list)
    sun_s: dict[int, list[float]] = defaultdict(list)
    years: set[int] = set()
    for i, t in enumerate(times):
        day = date.fromisoformat(t)
        idx = _ref_index(day)

        def val(name: str, i: int = i):
            arr = daily.get(name) or []
            return arr[i] if i < len(arr) else None

        if (v := val("temperature_2m_max")) is not None:
            tmax_s[idx].append(v)
            years.add(day.year)
        if (v := val("temperature_2m_min")) is not None:
            tmin_s[idx].append(v)
        if (v := val("precipitation_sum")) is not None:
            rain_s[idx].append(v)
            wet_s[idx].append(1.0 if v >= RAINY_DAY_MM else 0.0)
        if (v := val("sunshine_duration")) is not None:
            sun_s[idx].append(v / 3600.0)

    sea_s: dict[int, list[float]] = defaultdict(list)
    sea_years: set[int] = set()
    hourly = (marine or {}).get("hourly") or {}
    by_day: dict[str, list[float]] = defaultdict(list)
    for t, v in zip(hourly.get("time") or [], hourly.get("sea_surface_temperature") or [], strict=False):
        if v is not None:
            by_day[t[:10]].append(v)
    for d, values in by_day.items():
        day = date.fromisoformat(d)
        sea_s[_ref_index(day)].append(mean(values))
        sea_years.add(day.year)

    series = {
        "tmax": _smooth(tmax_s),
        "tmin": _smooth(tmin_s),
        "rain_mm": _smooth(rain_s),
        "rain_prob": _smooth(wet_s),
        "sun_h": _smooth(sun_s),
        "sea": _smooth(sea_s),
    }
    days = {}
    for i in range(366):
        entry = {name: values[i] for name, values in series.items() if i in values}
        if entry:
            days[_mmdd(i)] = entry
    return {"years": sorted(years), "sea_years": sorted(sea_years), "days": days}


async def _get_json(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    data = resp.json()
    if data.get("error"):
        raise WeatherUnavailable(str(data.get("reason")))
    return data


async def fetch_normals(client: httpx.AsyncClient, lat: float, lon: float, today: date) -> dict:
    first_air = date(today.year - AIR_YEARS, 1, 1)
    first_sea = date(today.year - SEA_YEARS, 1, 1)
    last = date(today.year - 1, 12, 31)
    archive = await _get_json(
        client,
        ARCHIVE_URL,
        {
            "latitude": lat, "longitude": lon, "start_date": first_air.isoformat(),
            "end_date": last.isoformat(), "daily": DAILY_VARS, "timezone": "auto",
        },
    )
    try:
        marine = await _get_json(
            client,
            MARINE_URL,
            {
                "latitude": lat, "longitude": lon, "start_date": first_sea.isoformat(),
                "end_date": last.isoformat(), "hourly": "sea_surface_temperature",
                "timezone": "auto", "cell_selection": "sea",
            },
        )
    except (httpx.HTTPError, WeatherUnavailable, ValueError) as exc:
        # Inland destination or marine API down: air data is still useful.
        logger.warning("Marine data for %s,%s unavailable: %s", lat, lon, exc)
        marine = None
    return compute_normals(archive, marine)


async def get_normals(
    session: AsyncSession, location: Location, client: httpx.AsyncClient, today: date
) -> dict:
    key = grid_key(location.latitude, location.longitude)
    row = (
        await session.execute(select(ClimateNormals).where(ClimateNormals.grid_key == key))
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    if row and now - row.fetched_at < NORMALS_MAX_AGE:
        return row.data
    try:
        data = await fetch_normals(client, location.latitude, location.longitude, today)
    except (httpx.HTTPError, ValueError, WeatherUnavailable) as exc:
        if row:  # stale beats nothing
            return row.data
        raise WeatherUnavailable(str(exc)) from exc
    if not data["days"]:
        raise WeatherUnavailable("no climate data for this location")
    await upsert(session, ClimateNormals, "grid_key", {
        "grid_key": key, "latitude": location.latitude, "longitude": location.longitude,
        "data": data, "fetched_at": now,
    })
    return data


async def fetch_forecast(
    client: httpx.AsyncClient, lat: float, lon: float
) -> dict[str, dict[str, float]]:
    """Per-day forecast {"2026-12-20": {"tmax":..,"tmin":..,"rain_mm":..,"rain_prob":..,"sun_h":..,"sea":..}}."""
    out: dict[str, dict[str, float]] = defaultdict(dict)
    data = await _get_json(
        client,
        FORECAST_URL,
        {
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": FORECAST_DAYS,
            "daily": DAILY_VARS + ",precipitation_probability_max",
        },
    )
    daily = data.get("daily") or {}
    for i, t in enumerate(daily.get("time") or []):
        def pick(name: str, i: int = i):
            arr = daily.get(name) or []
            return arr[i] if i < len(arr) else None

        for src, dst, scale in (
            ("temperature_2m_max", "tmax", 1), ("temperature_2m_min", "tmin", 1),
            ("precipitation_sum", "rain_mm", 1), ("sunshine_duration", "sun_h", 1 / 3600),
            ("precipitation_probability_max", "rain_prob", 1 / 100),
        ):
            v = pick(src)
            if v is not None:
                out[t][dst] = round(v * scale, 2)
    try:
        marine = await _get_json(
            client,
            MARINE_URL,
            {
                "latitude": lat, "longitude": lon, "timezone": "auto", "cell_selection": "sea",
                "hourly": "sea_surface_temperature", "forecast_days": MARINE_FORECAST_DAYS,
            },
        )
        hourly = marine.get("hourly") or {}
        by_day: dict[str, list[float]] = defaultdict(list)
        for t, v in zip(hourly.get("time") or [], hourly.get("sea_surface_temperature") or [], strict=False):
            if v is not None:
                by_day[t[:10]].append(v)
        for d, values in by_day.items():
            out[d]["sea"] = round(mean(values), 2)
    except (httpx.HTTPError, WeatherUnavailable, ValueError) as exc:
        logger.warning("Marine forecast for %s,%s unavailable: %s", lat, lon, exc)
    return dict(out)


def _label(tmax: float | None, sea: float | None, rainy_share: float | None) -> str:
    if tmax is None:
        return "brak danych"
    if tmax >= 35:
        text = "upał"
    elif tmax >= 28:
        text = "gorąco"
    elif tmax >= 24:
        text = "ciepło, plażowo"
    elif tmax >= 19:
        text = "przyjemnie, raczej nie na plażę"
    else:
        text = "chłodno"
    if sea is not None:
        if sea >= 24:
            text += ", ciepłe morze"
        elif sea >= 21:
            text += ", morze do kąpieli"
        else:
            text += ", zimne morze"
    if rainy_share is not None and rainy_share >= 0.3:
        text += ", często pada"
    return text


def summarize_trip(
    departure: date,
    return_date: date,
    normals: dict | None,
    forecast: dict[str, dict[str, float]] | None = None,
) -> dict:
    """Average the trip's days (departure up to the day before return) into one summary."""
    days: list[dict] = []
    current = departure
    last = max(return_date - timedelta(days=1), departure)
    while current <= last:
        normal = (normals or {}).get("days", {}).get(current.strftime("%m-%d"), {})
        fc = (forecast or {}).get(current.isoformat(), {})
        entry: dict = {"date": current.isoformat()}
        for name in ("tmax", "tmin", "rain_mm", "rain_prob", "sun_h", "sea"):
            if name in fc:
                entry[name] = fc[name]
            elif name in normal:
                entry[name] = normal[name]
        entry["source"] = "forecast" if fc else "climate" if normal else "none"
        days.append(entry)
        current += timedelta(days=1)

    def avg(name: str) -> float | None:
        values = [d[name] for d in days if name in d]
        return round(mean(values), 1) if values else None

    # Whole-trip totals only when every day has data; a partial sum would look like less rain.
    covered = [d for d in days if d["source"] != "none"]
    partial = len(covered) < len(days)
    rain_probs = [d["rain_prob"] for d in days if "rain_prob" in d]
    complete_rain = bool(days) and len(rain_probs) == len(days)
    rainy_days = round(sum(rain_probs), 1) if complete_rain else None
    rain_mm = [d["rain_mm"] for d in days if "rain_mm" in d]
    sources = {d["source"] for d in covered}
    source = "forecast" if sources == {"forecast"} else "mixed" if len(sources) > 1 else "climate"
    tmax, sea = avg("tmax"), avg("sea")
    rain_share = sum(rain_probs) / len(rain_probs) if rain_probs else None
    return {
        "partial": partial,
        "covered_days": len(covered),
        "source": source,
        "air_temp_max": tmax,
        "air_temp_min": avg("tmin"),
        "sea_temp": sea,
        "sunshine_hours": avg("sun_h"),
        "rainy_days": rainy_days,
        "precipitation_mm": round(sum(rain_mm), 1) if days and len(rain_mm) == len(days) else None,
        "trip_days": len(days),
        "summary": _label(tmax, sea, rain_share),
        "daily": days,
    }


async def trip_weather(
    session: AsyncSession,
    location: Location,
    departure: date,
    return_date: date,
    *,
    client: httpx.AsyncClient | None = None,
    today: date | None = None,
) -> dict:
    today = today or date.today()
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=30)
    normals_error: WeatherUnavailable | None = None
    try:
        try:
            normals = await get_normals(session, location, client, today)
        except WeatherUnavailable as exc:
            normals, normals_error = {}, exc
        forecast = None
        if departure <= today + timedelta(days=FORECAST_DAYS - 1) and return_date >= today:
            try:
                forecast = await fetch_forecast(client, location.latitude, location.longitude)
            except (httpx.HTTPError, ValueError, WeatherUnavailable) as exc:
                logger.warning("Forecast unavailable, using climate normals: %s", exc)
    finally:
        if own_client:
            await client.aclose()
    if normals_error and not forecast:
        raise normals_error

    result = summarize_trip(departure, return_date, normals, forecast)
    result["location"] = {
        "label": location.label,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "precision": location.source,
        "key": location.key,
    }
    result["basis"] = {
        "air_years": normals.get("years", []),
        "sea_years": normals.get("sea_years", []),
        "provider": "Open-Meteo (ERA5, Marine API, Forecast API)",
        "note": (
            f"Dane tylko dla {result['covered_days']} z {result['trip_days']} dni; "
            "sumy opadów pominięte."
            if result["partial"]
            else "Średnie z tych samych dni w poprzednich latach, nie prognoza."
            if result["source"] == "climate"
            else "Prognoza Open-Meteo; dni poza zasięgiem prognozy uzupełnione średnimi z lat."
        ),
    }
    return result
