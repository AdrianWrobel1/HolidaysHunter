"""Hotele tab: ranking of hotels with bookable offers, and one hotel's score explained."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.hotels.features import KIDS_FEATURES
from app.hotels.ranking import HotelRank, matches_query, ranked_hotels, snapshot_ratings
from app.services.personal_service import hotel_norm, load_blacklist

router = APIRouter(prefix="/api/hotel-ranking", tags=["hotels"])

Sort = Literal["score", "rating", "price", "value", "deal", "offers", "reviews"]

_SORTS = {
    "score": lambda h: (-h.score, h.min_pp),
    "rating": lambda h: (-(h.parts["guests"]["score"]), -(h.rating or 0), h.min_pp),
    "price": lambda h: (h.min_pp, -h.score),
    "value": lambda h: (-(h.parts["value"]["score"] if "value" in h.parts else -1), -h.score),
    "deal": lambda h: (-(h.best_deal if h.best_deal is not None else -1), -h.score),
    "offers": lambda h: (-h.offers, -h.score),
    "reviews": lambda h: (-(h.review_count or 0), -h.score),
}


def _split(v: str | None) -> list[str]:
    return [x for x in (v or "").split(",") if x]


@router.get("")
async def hotel_ranking(
    country: str | None = None,
    region: str | None = None,
    q: str | None = Query(None, max_length=100),
    stars_min: float | None = Query(None, ge=1, le=5),
    rating_min: float | None = Query(None, ge=0, le=10),
    max_pp: float | None = Query(None, gt=0),
    meal: str | None = None,
    tags: str | None = Query(None, description="comma separated, all required"),
    kids: bool = False,
    beach_max: int | None = Query(None, gt=0),
    hide_warnings: bool = False,
    sort: Sort = "score",
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    pool = await ranked_hotels(session, await load_blacklist(session))

    # country/region overview is built before the country filter so the picker shows everything
    countries: dict[str, dict] = {}
    for h in pool:
        c = countries.setdefault(h.country, {"country": h.country, "hotels": 0, "min_pp": h.min_pp, "top": h.name})
        c["hotels"] += 1
        c["min_pp"] = min(c["min_pp"], h.min_pp)
    regions: dict[str, int] = defaultdict(int)
    if country:
        for h in pool:
            if h.country == country and h.region:
                regions[h.region] += 1

    want_tags = _split(tags)
    out: list[tuple[HotelRank, float]] = []  # hotel, its "from" price for the chosen board
    for h in pool:
        price = h.min_pp_by_meal.get(meal) if meal else h.min_pp
        if price is None:
            continue
        if country and h.country != country:
            continue
        if region and h.region != region:
            continue
        if q and not matches_query(h, q):
            continue
        if stars_min and (h.stars or 0) < stars_min:
            continue
        if rating_min and (h.rating or 0) < rating_min:
            continue
        if max_pp and price > max_pp:
            continue
        if want_tags and not all(t in h.tags for t in want_tags):
            continue
        if kids and not any(t in h.tags for t in KIDS_FEATURES):
            continue
        if beach_max and not (
            (h.beach_m is not None and h.beach_m <= beach_max)
            or (h.beach_m is None and beach_max >= 200 and "przy_plazy" in h.tags)
        ):
            continue
        if hide_warnings and any(w["level"] == "warn" for w in h.warnings):
            continue
        out.append((h, price))
    sorter = _SORTS[sort]
    out.sort(key=lambda hp: (hp[1], -hp[0].score) if sort == "price" else sorter(hp[0]))

    return {
        "total": len(out),
        "items": [{**h.as_dict(), "min_pp": price} for h, price in out[offset : offset + limit]],
        "countries": sorted(countries.values(), key=lambda c: -c["hotels"]),
        "regions": [{"region": r, "hotels": n} for r, n in sorted(regions.items(), key=lambda kv: -kv[1])],
        "hotels_total": len(pool),
    }


@router.get("/hotel")
async def hotel_score(
    name: str = Query(..., min_length=1),
    country: str = Query(..., min_length=1),
    session: AsyncSession = Depends(get_session),
):
    """One hotel's score with every part explained, its ranks and nearby alternatives."""
    hotels = await ranked_hotels(session, await load_blacklist(session))
    key = hotel_norm(name)
    h = next((x for x in hotels if x.key == key and x.country == country), None)
    ranked_in = hotels
    if h is None:
        # A hidden hotel still gets its own score when opened directly: ranked (and counted)
        # without the blacklist, while alternatives below still come from the filtered list.
        ranked_in = await ranked_hotels(session)
        h = next((x for x in ranked_in if x.key == key and x.country == country), None)
    if h is None:
        raise HTTPException(404, "Ten hotel nie ma teraz ofert do kupienia, więc nie ma go w rankingu")
    same_country = [x for x in hotels if x.country == country]  # blacklist already applied
    same_region = [x for x in same_country if h.region and x.region == h.region]
    neighbours = [x for x in (same_region or same_country) if x.key != h.key][:6]
    rank_country_size = sum(1 for x in ranked_in if x.country == country)
    rank_region_size = sum(1 for x in ranked_in if x.country == country and x.region == h.region)
    cheaper_better = sorted(
        (x for x in same_country if x.key != h.key and x.score > h.score and x.min_pp <= h.min_pp),
        key=lambda x: (-x.score, x.min_pp),
    )[:3]
    return {
        "hotel": h.as_dict(full=True),
        "country_size": rank_country_size,
        "region_size": rank_region_size if h.region else None,
        "neighbours": [x.as_dict() for x in neighbours],
        "cheaper_better": [x.as_dict() for x in cheaper_better],
    }


@router.post("/snapshot")
async def run_snapshot(session: AsyncSession = Depends(get_session)):
    """Store today's ratings now (the scheduler does it daily)."""
    return await snapshot_ratings(session)
