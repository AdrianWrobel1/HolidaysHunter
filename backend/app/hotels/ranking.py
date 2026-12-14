"""Hotel ranking ("Hotele" tab): one score per hotel from data we actually store.

A hotel is identified like on the hotel page: hotel_norm(name) + country, so all agencies'
offers of one hotel are counted together. Only bookable offers departing today or later count
for prices; ratings come from the newest value each review source shows (any offer).

The score (0-100) is a weighted average of five parts. A part with no data is left out and
the remaining weights are scaled up, except guest reviews, which always count: with no reviews
the hotel gets the neutral prior (see GUEST_PRIOR), so an unknown hotel can't top the list.

- Opinie gości (45%): Bayesian average of the review score (few reviews pull towards 7.5),
- Cena do standardu (25%): median price per person per night vs hotels with the same stars
  in the same country (needs PEER_MIN hotels in the group),
- Okazje teraz (10%): best Deal Score among its offers (50 = usual price for similar trips),
- Położenie (10%): beach distance and airport transfer (OpenStreetMap, app.hotels.places),
- Wybór terminów (10%): number of bookable variants and agencies selling the hotel.

Warnings use the same data: few or conflicting reviews, weak ITAKA category scores, a far
beach or a long transfer, and a falling rating (from hotel_rating_snapshots).
"""

from __future__ import annotations

import asyncio
import math
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Float, and_, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.locations import fold
from app.enrichment.reviews import CATEGORY_LABELS, SOURCE_LABELS
from app.hotels.features import FEATURE_LABELS, KIDS_FEATURES
from app.models.hotel_rating import HotelRatingSnapshot
from app.models.offer import Offer
from app.services.personal_service import Blacklist, hotel_norm_sql

WEIGHTS = {"guests": 45, "value": 25, "deal": 10, "location": 10, "choice": 10}
PART_LABELS = {
    "guests": "Opinie gości",
    "value": "Cena do standardu",
    "deal": "Okazje teraz",
    "location": "Położenie",
    "choice": "Wybór terminów",
}
GUEST_PRIOR = 7.5  # neutral review score a hotel starts from
GUEST_PRIOR_WEIGHT = 50  # "worth" of the prior in reviews
GUEST_NO_COUNT = 10  # a score shown without a review count counts as this many reviews
GUEST_FLOOR, GUEST_TOP = 6.0, 9.5  # Bayesian score -> 0 .. 100
PEER_MIN = 5
FEW_REVIEWS = 20
DISAGREEMENT = 1.5
WEAK_CATEGORY = 7.0
STRONG_CATEGORY = 8.8
FAR_BEACH_M = 1500
LONG_TRANSFER_MIN = 120
RATING_DROP = 0.3
HISTORY_DAYS = 365
RECENT_MAX_ERROR = 0.5  # max uncertainty (points) of the "recent reviews" average we show
CACHE_SECONDS = 600
CACHE_MAX_ENTRIES = 8


@dataclass
class SourceRating:
    source: str
    rating: float
    review_count: int | None
    positive_pct: int | None
    categories: dict[str, float]


@dataclass
class RatingTrend:
    source: str
    since: date
    rating_from: float
    rating_to: float
    count_from: int | None
    count_to: int | None
    recent_avg: float | None  # average of the reviews added since `since`, when precise enough
    recent_count: int | None

    @property
    def delta(self) -> float:
        return round(self.rating_to - self.rating_from, 1)

    @property
    def dropping(self) -> bool:
        if self.delta <= -RATING_DROP:
            return True
        return self.recent_avg is not None and self.recent_avg <= self.rating_from - 2 * RATING_DROP

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "label": SOURCE_LABELS.get(self.source, self.source),
            "since": self.since.isoformat(),
            "rating_from": self.rating_from,
            "rating_to": self.rating_to,
            "delta": self.delta,
            "count_from": self.count_from,
            "count_to": self.count_to,
            "recent_avg": self.recent_avg,
            "recent_count": self.recent_count,
            "dropping": self.dropping,
        }


@dataclass
class HotelRank:
    key: str
    country: str
    name: str
    region: str | None
    city: str | None
    stars: float | None
    image_url: str | None
    providers: list[str]
    meals: list[str]
    offers: int
    min_pp: float
    median_pp: float
    median_ppn: float  # per person per night
    best_deal: int | None
    hot_deals: int
    beach_m: int | None
    transfer_min: int | None
    tags: list[str]
    min_pp_by_meal: dict[str, float] = field(default_factory=dict)
    ratings: list[SourceRating] = field(default_factory=list)
    trends: list[RatingTrend] = field(default_factory=list)
    # filled by score_hotels()
    rating: float | None = None
    review_count: int | None = None
    positive_pct: int | None = None
    categories: dict[str, float] = field(default_factory=dict)
    parts: dict[str, dict] = field(default_factory=dict)
    score: int = 0
    rank_country: int = 0
    rank_region: int | None = None
    peer_median_ppn: float | None = None
    peer_label: str | None = None
    warnings: list[dict] = field(default_factory=list)
    highlights: list[str] = field(default_factory=list)

    def as_dict(self, *, full: bool = False) -> dict:
        d = {
            "name": self.name,
            "country": self.country,
            "region": self.region,
            "city": self.city,
            "stars": self.stars,
            "image_url": self.image_url,
            "providers": self.providers,
            "meals": self.meals,
            "offers": self.offers,
            "min_pp": self.min_pp,
            "median_pp": self.median_pp,
            "best_deal": self.best_deal,
            "hot_deals": self.hot_deals,
            "beach_m": self.beach_m,
            "transfer_min": self.transfer_min,
            "tags": self.tags,
            "rating": self.rating,
            "review_count": self.review_count,
            "score": self.score,
            "score_label": score_label(self.score),
            "rank_country": self.rank_country,
            "rank_region": self.rank_region,
            "parts": [
                {"key": k, "label": PART_LABELS[k], "weight": WEIGHTS[k], **self.parts[k]}
                for k in WEIGHTS
                if k in self.parts
            ],
            "warnings": self.warnings,
            "highlights": self.highlights,
            "rating_dropping": any(t.dropping for t in self.trends),
        }
        if full:
            d["positive_pct"] = self.positive_pct
            d["categories"] = [
                {"key": k, "label": CATEGORY_LABELS.get(k, k), "score": v}
                for k, v in sorted(self.categories.items(), key=lambda kv: -kv[1])
            ]
            d["sources"] = [
                {
                    "source": r.source,
                    "label": SOURCE_LABELS.get(r.source, r.source),
                    "rating": r.rating,
                    "review_count": r.review_count,
                }
                for r in self.ratings
            ]
            d["trends"] = [t.as_dict() for t in self.trends]
            d["peer_median_ppn"] = self.peer_median_ppn
            d["peer_label"] = self.peer_label
            d["median_ppn"] = self.median_ppn
        return d


def score_label(score: int) -> str:
    if score >= 80:
        return "Wybitny"
    if score >= 70:
        return "Bardzo dobry"
    if score >= 60:
        return "Dobry"
    if score >= 50:
        return "Przeciętny"
    return "Słabszy"


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _lerp(x: float, x0: float, x1: float) -> float:
    """x0 -> 0, x1 -> 100 (works for x1 < x0 too), clamped."""
    return _clamp((x - x0) / (x1 - x0) * 100)


def _n(x: float) -> str:
    """8.3 -> "8,3" (Polish decimal comma)."""
    return f"{x:.1f}".replace(".", ",")


def _pl_reviews(n: int) -> str:
    if n == 1:
        return "opinia"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "opinie"
    return "opinii"


# --- pure scoring --------------------------------------------------------------------------------


def combine_ratings(ratings: list[SourceRating]) -> tuple[float | None, int | None, int | None, dict[str, float]]:
    """Review-count-weighted score over sources; ITAKA's categories when present."""
    if not ratings:
        return None, None, None, {}
    counted = [r for r in ratings if r.review_count]
    if counted:
        total = sum(r.review_count for r in counted)
        rating = sum(r.rating * r.review_count for r in counted) / total
    else:
        total = None
        rating = sum(r.rating for r in ratings) / len(ratings)
    positive = next((r.positive_pct for r in ratings if r.positive_pct is not None), None)
    categories = next((r.categories for r in ratings if r.categories), {})
    return round(rating, 1), total, positive, categories


def guest_part(rating: float | None, count: int | None) -> dict:
    n = 0 if rating is None else (count if count else GUEST_NO_COUNT)
    bayes = (GUEST_PRIOR * GUEST_PRIOR_WEIGHT + (rating or 0) * n) / (GUEST_PRIOR_WEIGHT + n)
    score = _lerp(bayes, GUEST_FLOOR, GUEST_TOP)
    if rating is None:
        why = "Żadne biuro nie pokazuje ocen gości, więc liczymy neutralne 7,5/10."
    elif not count:
        why = f"Ocena gości {_n(rating)}/10, ale biuro nie podaje liczby opinii, więc liczy się ostrożnie."
    elif count < FEW_REVIEWS:
        why = f"Ocena {_n(rating)}/10 z zaledwie {count} {_pl_reviews(count)}, więc przyciągamy ją do średniej."
    else:
        why = f"Ocena gości {_n(rating)}/10 z {count} {_pl_reviews(count)}."
    return {"score": round(score), "why": why, "data": rating is not None}


def value_part(median_ppn: float, peer_ppn: float | None, peer_label: str | None) -> dict | None:
    if not peer_ppn:
        return None
    ratio = median_ppn / peer_ppn
    score = _lerp(ratio, 1.35, 0.65)  # 35% cheaper than peers = 100, 35% dearer = 0
    pct = round((ratio - 1) * 100)
    if abs(pct) < 3:
        why = f"Cena za noc jak w innych hotelach ({peer_label})."
    elif pct < 0:
        why = f"Za noc średnio {-pct}% taniej niż inne hotele ({peer_label})."
    else:
        why = f"Za noc średnio {pct}% drożej niż inne hotele ({peer_label})."
    return {"score": round(score), "why": why, "data": True}


def deal_part(best_deal: int | None, hot_deals: int) -> dict | None:
    if best_deal is None:
        return None
    score = _lerp(best_deal, 30, 90)
    if best_deal >= 70:
        why = f"Najlepsza oferta ma Deal Score {best_deal}/100 – wyraźnie taniej niż zwykle"
        why += f" ({hot_deals} takich ofert)." if hot_deals > 1 else "."
    elif best_deal >= 55:
        why = f"Najlepsza oferta ma Deal Score {best_deal}/100 – trochę taniej niż zwykle."
    else:
        why = f"Najlepsza oferta ma Deal Score {best_deal}/100 – ceny w normie albo wyżej."
    return {"score": round(score), "why": why, "data": True}


def _beach_score(m: int) -> float:
    for limit, s in ((100, 100), (250, 90), (500, 75), (1000, 55), (2000, 30)):
        if m <= limit:
            return s
    return 10


def location_part(beach_m: int | None, transfer_min: int | None, tags: list[str]) -> dict | None:
    bits, scores = [], []
    if beach_m is not None:
        scores.append((_beach_score(beach_m), 0.7))
        bits.append(f"plaża {beach_m} m" if beach_m < 1000 else f"plaża {_n(beach_m / 1000)} km")
    elif "przy_plazy" in tags:
        scores.append((85, 0.7))
        bits.append("przy plaży wg biura")
    if transfer_min is not None:
        scores.append((_lerp(transfer_min, 150, 20), 0.3))
        bits.append(f"transfer ok. {transfer_min} min")
    if not scores:
        return None
    total_w = sum(w for _, w in scores)
    score = sum(s * w for s, w in scores) / total_w
    return {"score": round(score), "why": ", ".join(bits).capitalize() + " (OpenStreetMap).", "data": True}


def choice_part(offers: int, providers: int) -> dict:
    score = _clamp(math.log10(max(offers, 1)) / math.log10(300) * 80 + min(providers - 1, 2) * 10)
    agencies = "1 biuro" if providers == 1 else f"{providers} biura" if providers < 5 else f"{providers} biur"
    return {"score": round(score), "why": f"{offers} wariantów do kupienia, sprzedaje {agencies}.", "data": True}


def hotel_warnings(h: HotelRank) -> tuple[list[dict], list[str]]:
    warn: list[dict] = []
    good: list[str] = []
    if h.rating is None:
        warn.append({"code": "no_reviews", "level": "info", "text": "Brak ocen gości w biurach – sprawdź opinie w innym serwisie."})
    elif h.review_count is not None and h.review_count < FEW_REVIEWS:
        warn.append({"code": "few_reviews", "level": "info", "text": f"Tylko {h.review_count} {_pl_reviews(h.review_count)} – ocena mało pewna."})
    scores = [r.rating for r in h.ratings]
    if len(scores) > 1 and max(scores) - min(scores) >= DISAGREEMENT:
        warn.append({
            "code": "sources_disagree", "level": "warn",
            "text": f"Biura pokazują różne oceny ({_n(min(scores))}–{_n(max(scores))}/10) – warto doczytać opinie.",
        })
    if h.positive_pct is not None and h.positive_pct <= 70:
        warn.append({"code": "low_positive", "level": "warn", "text": f"Tylko {h.positive_pct}% pozytywnych opinii (ITAKA)."})
    for k, v in sorted(h.categories.items(), key=lambda kv: kv[1]):
        label = CATEGORY_LABELS.get(k, k)
        if v <= WEAK_CATEGORY:
            warn.append({"code": f"weak_{k}", "level": "warn", "text": f"{label} oceniane słabo: {_n(v)}/10 (ITAKA)."})
        elif v >= STRONG_CATEGORY and len(good) < 3:
            good.append(f"{label} {_n(v)}/10")
    for t in h.trends:
        if not t.dropping:
            continue
        src = SOURCE_LABELS.get(t.source, t.source)
        text = f"Ocena spada: {_n(t.rating_from)} → {_n(t.rating_to)} od {t.since.strftime('%d.%m.%Y')} ({src})."
        if t.recent_avg is not None:
            text += f" Nowe opinie ({t.recent_count}) średnio ok. {_n(t.recent_avg)}/10."
        warn.append({"code": "rating_drop", "level": "warn", "text": text})
    if h.beach_m is not None and h.beach_m > FAR_BEACH_M:
        warn.append({"code": "far_beach", "level": "info", "text": f"Do plaży ok. {_n(h.beach_m / 1000)} km – raczej dojazd niż spacer."})
    elif h.beach_m is not None and h.beach_m <= 250:
        good.append(f"Plaża {h.beach_m} m")
    if h.transfer_min is not None and h.transfer_min > LONG_TRANSFER_MIN:
        warn.append({"code": "long_transfer", "level": "info", "text": f"Długi transfer z lotniska: ok. {h.transfer_min} min."})
    elif h.transfer_min is not None and h.transfer_min <= 40:
        good.append(f"Transfer {h.transfer_min} min")
    kids = [FEATURE_LABELS[t] for t in h.tags if t in KIDS_FEATURES]
    if kids:
        good.append(", ".join(kids[:2]))
    if len(h.providers) >= 3:
        good.append(f"{len(h.providers)} biura – łatwo porównać ceny")
    return warn, good


def score_hotels(hotels: list[HotelRank]) -> list[HotelRank]:
    """Fill rating, parts, score, ranks, warnings. Pure (no I/O); returns hotels best first."""
    for h in hotels:
        h.rating, h.review_count, h.positive_pct, h.categories = combine_ratings(h.ratings)

    by_group: dict[tuple[str, int | None], list[float]] = defaultdict(list)
    for h in hotels:
        stars = int(h.stars) if h.stars else None
        by_group[(h.country, stars)].append(h.median_ppn)

    for h in hotels:
        stars = int(h.stars) if h.stars else None
        group = by_group[(h.country, stars)]
        # Only hotels with the same stars are fair to compare; with too few, the part is left out.
        if stars and len(group) >= PEER_MIN:
            peers, label = group, f"{stars}★ w kraju {h.country}"
        else:
            peers, label = [], None
        h.peer_median_ppn = round(statistics.median(peers), 2) if peers else None
        h.peer_label = label

        parts = {
            "guests": guest_part(h.rating, h.review_count),
            "value": value_part(h.median_ppn, h.peer_median_ppn, label),
            "deal": deal_part(h.best_deal, h.hot_deals),
            "location": location_part(h.beach_m, h.transfer_min, h.tags),
            "choice": choice_part(h.offers, len(h.providers)),
        }
        h.parts = {k: v for k, v in parts.items() if v is not None}
        total_w = sum(WEIGHTS[k] for k in h.parts)
        h.score = round(sum(WEIGHTS[k] * p["score"] for k, p in h.parts.items()) / total_w)
        h.warnings, h.highlights = hotel_warnings(h)

    hotels.sort(key=lambda h: (-h.score, -(h.rating or 0), h.min_pp))
    country_pos: dict[str, int] = defaultdict(int)
    region_pos: dict[tuple[str, str], int] = defaultdict(int)
    for h in hotels:
        country_pos[h.country] += 1
        h.rank_country = country_pos[h.country]
        if h.region:
            region_pos[(h.country, h.region)] += 1
            h.rank_region = region_pos[(h.country, h.region)]
    return hotels


def rating_trends(rows: list[tuple[str, date, float, int | None]], today: date) -> list[RatingTrend]:
    """rows: (source, observed_on, rating, review_count) of one hotel, any order."""
    by_source: dict[str, list[tuple[date, float, int | None]]] = defaultdict(list)
    for source, day, rating, count in rows:
        if day >= today - timedelta(days=HISTORY_DAYS):
            by_source[source].append((day, float(rating), count))
    out = []
    for source, items in sorted(by_source.items()):
        items.sort()
        if len(items) < 2:
            continue
        (d0, r0, n0), (_, r1, n1) = items[0], items[-1]
        recent_avg = recent_count = None
        if n0 and n1 and n1 > n0:
            new = n1 - n0
            # Published scores are rounded to 0.1, so the derived average of the new reviews
            # is only shown when that rounding moves it by less than RECENT_MAX_ERROR.
            error = 0.05 * (n0 + n1) / new
            if error <= RECENT_MAX_ERROR:
                recent_avg = round(_clamp((r1 * n1 - r0 * n0) / new, 0, 10), 1)
                recent_count = new
        out.append(RatingTrend(source, d0, r0, r1, n0, n1, recent_avg, recent_count))
    return out


# --- database ------------------------------------------------------------------------------------


def _source_col():
    return func.coalesce(Offer.review_source, Offer.provider)


async def _newest_ratings(session: AsyncSession) -> dict[tuple[str, str], list[SourceRating]]:
    key = hotel_norm_sql()
    src = _source_col()
    stmt = (
        select(key.label("k"), Offer.country, src.label("src"), Offer.hotel_rating, Offer.review_count, Offer.review_details)
        .where(Offer.hotel_rating.is_not(None))
        .distinct(key, Offer.country, src)
        .order_by(key, Offer.country, src, Offer.last_seen_at.desc())
    )
    out: dict[tuple[str, str], list[SourceRating]] = defaultdict(list)
    for r in (await session.execute(stmt)).all():
        details = r.review_details or {}
        cats = {k: float(v) for k, v in (details.get("categories") or {}).items() if isinstance(v, (int, float))}
        out[(r.k, r.country)].append(
            SourceRating(r.src, float(r.hotel_rating), r.review_count, details.get("positive_pct"), cats)
        )
    return out


async def load_hotels(
    session: AsyncSession, today: date | None = None, exclude: list | None = None
) -> list[HotelRank]:
    """``exclude``: extra SQL conditions on offers (the blacklist), applied before aggregating
    so a hidden agency or offer never supplies a price or a Deal Score."""
    today = today or datetime.now(UTC).date()
    key = hotel_norm_sql()
    live = and_(Offer.is_available.is_(True), Offer.departure_date >= today, *(exclude or []))
    ppn = Offer.price_per_person / func.greatest(Offer.duration_nights, 1)
    stmt = (
        select(
            key.label("k"),
            Offer.country,
            func.min(Offer.hotel_name).label("name"),
            func.mode().within_group(Offer.region).label("region"),
            func.mode().within_group(Offer.city).label("city"),
            func.max(Offer.hotel_stars).label("stars"),
            func.max(Offer.image_url).label("image"),
            func.array_agg(Offer.provider.distinct()).label("providers"),
            func.array_agg(Offer.meal_type.distinct()).label("meals"),
            func.count().label("n"),
            func.min(Offer.price_per_person).label("min_pp"),
            func.percentile_cont(0.5).within_group(cast(Offer.price_per_person, Float)).label("med_pp"),
            func.percentile_cont(0.5).within_group(cast(ppn, Float)).label("med_ppn"),
            func.max(Offer.deal_score).label("best_deal"),
            func.count().filter(Offer.deal_score >= 70).label("hot"),
            func.min(Offer.beach_m).label("beach"),
            func.min(Offer.transfer_min).label("transfer"),
        )
        .where(live)
        .group_by(key, Offer.country)
    )
    rows = (await session.execute(stmt)).all()

    tag_rows = (
        await session.execute(
            select(key.label("k"), Offer.country, func.jsonb_array_elements_text(Offer.hotel_tags).label("tag"))
            .where(live, func.jsonb_typeof(Offer.hotel_tags) == "array")
            .distinct()
        )
    ).all()
    meal_rows = (
        await session.execute(
            select(key.label("k"), Offer.country, Offer.meal_type, func.min(Offer.price_per_person).label("p"))
            .where(live)
            .group_by(key, Offer.country, Offer.meal_type)
        )
    ).all()
    by_meal: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for m in meal_rows:
        if m.meal_type:
            by_meal[(m.k, m.country)][m.meal_type] = float(m.p)

    tags: dict[tuple[str, str], set[str]] = defaultdict(set)
    for t in tag_rows:
        tags[(t.k, t.country)].add(t.tag)

    ratings = await _newest_ratings(session)

    hist_rows = (
        await session.execute(
            select(
                HotelRatingSnapshot.hotel_key, HotelRatingSnapshot.country, HotelRatingSnapshot.source,
                HotelRatingSnapshot.observed_on, HotelRatingSnapshot.rating, HotelRatingSnapshot.review_count,
            ).where(HotelRatingSnapshot.observed_on >= today - timedelta(days=HISTORY_DAYS))
        )
    ).all()
    history: dict[tuple[str, str], list] = defaultdict(list)
    for r in hist_rows:
        history[(r.hotel_key, r.country)].append((r.source, r.observed_on, float(r.rating), r.review_count))

    hotels = []
    for r in rows:
        k = (r.k, r.country)
        order = [t for t in FEATURE_LABELS if t in tags.get(k, set())]
        hotels.append(
            HotelRank(
                key=r.k,
                country=r.country,
                name=r.name,
                region=r.region,
                city=r.city,
                stars=float(r.stars) if r.stars is not None else None,
                image_url=r.image,
                providers=sorted(p for p in r.providers if p),
                meals=sorted(m for m in r.meals if m),
                offers=r.n,
                min_pp=float(r.min_pp),
                median_pp=round(float(r.med_pp)),
                median_ppn=round(float(r.med_ppn), 2),
                best_deal=r.best_deal,
                hot_deals=r.hot,
                beach_m=r.beach,
                transfer_min=r.transfer,
                tags=order,
                min_pp_by_meal=by_meal.get(k, {}),
                ratings=ratings.get(k, []),
                trends=rating_trends(history.get(k, []), today),
            )
        )
    return score_hotels(hotels)


_cache: dict[str, tuple[float, list[HotelRank]]] = {}
_lock = asyncio.Lock()


def clear_cache() -> None:
    _cache.clear()


async def ranked_hotels(session: AsyncSession, blacklist: Blacklist | None = None) -> list[HotelRank]:
    """All hotels with bookable offers (minus the blacklist), best first.

    Cached for CACHE_SECONDS per blacklist content, so each search profile gets its own list."""
    cache_key = blacklist.model_dump_json() if blacklist else "-"
    async with _lock:
        hit = _cache.get(cache_key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        hotels = await load_hotels(session, exclude=blacklist.conditions() if blacklist else None)
        if len(_cache) >= CACHE_MAX_ENTRIES:
            _cache.clear()
        _cache[cache_key] = (time.monotonic(), hotels)
        return hotels


def matches_query(h: HotelRank, q: str) -> bool:
    words = fold(q).split()
    hay = fold(" ".join(filter(None, [h.name, h.region, h.city])))
    return all(w in hay for w in words)


# --- daily rating snapshot -----------------------------------------------------------------------


async def snapshot_ratings(session: AsyncSession, today: date | None = None) -> dict:
    """Store each hotel's newest rating per source when it differs from the last stored one."""
    today = today or datetime.now(UTC).date()
    newest = await _newest_ratings(session)
    last_rows = (
        await session.execute(
            select(
                HotelRatingSnapshot.hotel_key, HotelRatingSnapshot.country, HotelRatingSnapshot.source,
                HotelRatingSnapshot.rating, HotelRatingSnapshot.review_count,
            )
            .distinct(HotelRatingSnapshot.hotel_key, HotelRatingSnapshot.country, HotelRatingSnapshot.source)
            .order_by(
                HotelRatingSnapshot.hotel_key, HotelRatingSnapshot.country, HotelRatingSnapshot.source,
                HotelRatingSnapshot.observed_on.desc(),
            )
        )
    ).all()
    last = {(r.hotel_key, r.country, r.source): (float(r.rating), r.review_count) for r in last_rows}
    values = []
    for (k, country), items in newest.items():
        for s in items:
            if last.get((k, country, s.source)) == (s.rating, s.review_count):
                continue
            values.append({
                "hotel_key": k[:500], "country": country, "source": s.source, "rating": s.rating,
                "review_count": s.review_count, "positive_pct": s.positive_pct,
                "categories": s.categories or None, "observed_on": today,
            })
    for i in range(0, len(values), 1000):
        chunk = values[i : i + 1000]
        stmt = insert(HotelRatingSnapshot).values(chunk)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_hotel_rating_snapshot",
            set_={
                "rating": stmt.excluded.rating,
                "review_count": stmt.excluded.review_count,
                "positive_pct": stmt.excluded.positive_pct,
                "categories": stmt.excluded.categories,
                "updated_at": func.now(),
            },
        )
        await session.execute(stmt)
    await session.commit()
    clear_cache()
    return {"sources_seen": sum(len(v) for v in newest.values()), "stored": len(values)}
