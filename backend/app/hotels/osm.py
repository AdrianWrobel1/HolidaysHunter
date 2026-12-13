"""OpenStreetMap lookups: nearest beach (Overpass), airports (Overpass), hotel by name
(Overpass / Nominatim) and driving time (OSRM). All free services with fair-use limits,
so callers go slowly (one hotel at a time, a pause between hotels) and cache results.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "HolidaysHunter/1.0 (private, non-commercial holiday search)"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_URL = "https://router.project-osrm.org"

BEACH_RADIUS_M = 3000
AIRPORT_RADIUS_M = 200_000

# Airports Polish charters fly to. Among nearby airports these are preferred, so a hotel
# is matched to e.g. Antalya rather than to a closer domestic-only airfield.
CHARTER_AIRPORTS = {
    # Egipt, Turcja, Tunezja, Maroko
    "HRG", "SSH", "RMF", "MUH", "AYT", "GZP", "DLM", "BJV", "ADB", "DJE", "NBE", "MIR", "TUN",
    "RAK", "AGA",
    # Grecja, Cypr
    "HER", "CHQ", "RHO", "KGS", "ZTH", "CFU", "EFL", "PVK", "JMK", "JTR", "SKG", "KVA", "SMI",
    "MJT", "SKU", "JSI", "AOK", "PAS", "KLX", "LCA", "PFO", "ECN", "ATH",
    # Hiszpania, Portugalia, Włochy, Malta
    "TFS", "TFN", "LPA", "FUE", "ACE", "SPC", "PMI", "IBZ", "MAH", "AGP", "ALC", "BCN", "REU",
    "GRO", "LEI", "FAO", "FNC", "LIS", "OPO", "CTA", "PMO", "NAP", "BRI", "CAG", "OLB", "FCO",
    "BDS", "SUF", "CIA", "MLA",
    # Bałkany, Bułgaria
    "TIA", "TGD", "TIV", "DBV", "SPU", "ZAD", "PUY", "RJK", "BOJ", "VAR", "OHD",
    # dalekie kierunki
    "DXB", "DWC", "AUH", "RKT", "SHJ", "ZNZ", "MLE", "PUJ", "CUN", "VRA", "HAV", "HOG", "HKT",
    "BKK", "USM", "MCT", "SLL", "AQJ", "MBA", "CMB", "SID", "BVC", "MRU", "SEZ", "SGN", "CXR",
    "PQC", "DPS",
}


@dataclass
class Beach:
    distance_m: int
    name: str | None


@dataclass
class Airport:
    iata: str
    name: str
    lat: float
    lon: float
    charter: bool
    straight_km: float


@dataclass
class Route:
    minutes: int
    km: float
    source: str  # osrm | estimate


def _local_xy(lat0: float, lat: float, lon: float, lon0: float) -> tuple[float, float]:
    """Metres east/north of (lat0, lon0); accurate enough within a few km."""
    k = 111_320.0
    return (lon - lon0) * k * math.cos(math.radians(lat0)), (lat - lat0) * k


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _point_segment_m(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_in_polygon(px: float, py: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def distance_to_geometry_m(lat: float, lon: float, geometry: list[dict[str, float]]) -> float | None:
    """Shortest distance from the point to a polyline/polygon (0 inside a closed polygon)."""
    pts = [
        _local_xy(lat, g["lat"], g["lon"], lon)
        for g in geometry
        if isinstance(g, dict) and "lat" in g and "lon" in g
    ]
    if not pts:
        return None
    if len(pts) == 1:
        return math.hypot(*pts[0])
    if len(pts) >= 4 and pts[0] == pts[-1] and _point_in_polygon(0.0, 0.0, pts):
        return 0.0
    return min(
        _point_segment_m(0.0, 0.0, *pts[i], *pts[i + 1]) for i in range(len(pts) - 1)
    )


def nearest_beach(lat: float, lon: float, elements: list[dict[str, Any]]) -> Beach | None:
    best: Beach | None = None
    for el in elements:
        geoms: list[list[dict]] = []
        if el.get("type") == "node":
            geoms.append([{"lat": el.get("lat"), "lon": el.get("lon")}])
        elif el.get("geometry"):
            geoms.append(el["geometry"])
        for m in el.get("members") or []:
            if m.get("geometry"):
                geoms.append(m["geometry"])
        for g in geoms:
            d = distance_to_geometry_m(lat, lon, g)
            if d is not None and (best is None or d < best.distance_m):
                name = (el.get("tags") or {}).get("name:pl") or (el.get("tags") or {}).get("name")
                best = Beach(int(round(d)), name[:200] if name else None)
    return best


def airports_from(lat: float, lon: float, elements: list[dict[str, Any]]) -> list[Airport]:
    seen: dict[str, Airport] = {}
    for el in elements:
        tags = el.get("tags") or {}
        iata = str(tags.get("iata") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", iata):
            continue
        c = el.get("center") or ({"lat": el.get("lat"), "lon": el.get("lon")} if "lat" in el else None)
        if not c or c.get("lat") is None:
            continue
        if tags.get("aerodrome:type") == "military" or tags.get("military"):
            continue
        name = tags.get("name:pl") or tags.get("name:en") or tags.get("name") or iata
        ap = Airport(
            iata, name[:200], float(c["lat"]), float(c["lon"]), iata in CHARTER_AIRPORTS,
            haversine_m(lat, lon, float(c["lat"]), float(c["lon"])) / 1000,
        )
        if iata not in seen or ap.straight_km < seen[iata].straight_km:
            seen[iata] = ap
    return sorted(seen.values(), key=lambda a: a.straight_km)


def airport_candidates(airports: list[Airport], preferred: str | None, n: int = 3) -> list[Airport]:
    """The airport the agency flies to if known, else the nearest charter airports
    (others only when no charter airport is around)."""
    if preferred:
        hit = [a for a in airports if a.iata == preferred]
        if hit:
            return hit
    charter = [a for a in airports if a.charter]
    return (charter or airports)[:n]


def estimate_route(straight_km: float) -> Route:
    """Rough fallback: roads ~1.35x the straight line at ~55 km/h average."""
    km = straight_km * 1.35
    return Route(int(round(km / 55 * 60)), round(km, 1), "estimate")


class OsmClient:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._own = client is None
        self.client = client or httpx.AsyncClient(timeout=60, headers={"User-Agent": USER_AGENT})

    async def close(self) -> None:
        if self._own:
            await self.client.aclose()

    async def overpass(self, query: str) -> list[dict[str, Any]]:
        last: Exception | None = None
        for url in OVERPASS_URLS:
            try:
                resp = await self.client.post(url, data={"data": query})
                if resp.status_code == 200 and resp.text.lstrip().startswith("{"):
                    return resp.json().get("elements") or []
                last = RuntimeError(f"Overpass HTTP {resp.status_code}")
            except (httpx.HTTPError, ValueError) as exc:
                last = exc
        raise RuntimeError(f"Overpass unavailable: {last}")

    async def beach(self, lat: float, lon: float, radius_m: int = BEACH_RADIUS_M) -> Beach | None:
        q = (
            f"[out:json][timeout:40];("
            f'way["natural"="beach"](around:{radius_m},{lat},{lon});'
            f'relation["natural"="beach"](around:{radius_m},{lat},{lon});'
            f'node["natural"="beach"](around:{radius_m},{lat},{lon});'
            f");out geom;"
        )
        return nearest_beach(lat, lon, await self.overpass(q))

    async def airports(self, lat: float, lon: float) -> list[Airport]:
        q = (
            f"[out:json][timeout:40];"
            f'nwr["aeroway"="aerodrome"]["iata"](around:{AIRPORT_RADIUS_M},{lat},{lon});'
            f"out center tags;"
        )
        return airports_from(lat, lon, await self.overpass(q))

    async def find_hotel(
        self, name: str, near: tuple[float, float] | None, country_code: str | None
    ) -> tuple[float, float] | None:
        """Hotel coordinates by name: OSM objects tagged as accommodation near the
        destination, then Nominatim. None unless the name matches well."""
        core = re.sub(r"[^\w\s&'-]", " ", name).strip()
        core = re.sub(r"\s+", " ", core)
        if len(core) < 4:
            return None
        if near:
            pattern = re.escape(core).replace('"', "")
            q = (
                f"[out:json][timeout:40];"
                f'nwr["tourism"~"hotel|resort|apartment|guest_house|motel"]["name"~"{pattern}",i]'
                f"(around:60000,{near[0]},{near[1]});out center 5;"
            )
            try:
                els = await self.overpass(q)
            except RuntimeError:
                els = []
            for el in els:
                c = el.get("center") or ({"lat": el.get("lat"), "lon": el.get("lon")} if "lat" in el else None)
                if c and c.get("lat") is not None:
                    return float(c["lat"]), float(c["lon"])
        params: dict[str, Any] = {"q": core, "format": "jsonv2", "limit": 5}
        if country_code:
            params["countrycodes"] = country_code.lower()
        try:
            resp = await self.client.get(NOMINATIM_URL, params=params)
            hits = resp.json() if resp.status_code == 200 else []
        except (httpx.HTTPError, ValueError):
            hits = []
        for h in hits:
            if h.get("category") in ("tourism", "building", "leisure", "amenity") and h.get("lat"):
                lat, lon = float(h["lat"]), float(h["lon"])
                if near and haversine_m(lat, lon, *near) > 80_000:
                    continue
                return lat, lon
        return None

    async def drive(self, frm: tuple[float, float], to: tuple[float, float]) -> Route | None:
        url = f"{OSRM_URL}/route/v1/driving/{frm[1]},{frm[0]};{to[1]},{to[0]}"
        try:
            resp = await self.client.get(url, params={"overview": "false"})
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            return None
        routes = data.get("routes") or []
        if data.get("code") != "Ok" or not routes:
            return None
        r = routes[0]
        return Route(int(round(r["duration"] / 60)), round(r["distance"] / 1000, 1), "osrm")
