"""Taste model for the swipe cards. Deterministic and explainable, no AI.

Every swipe stores a few simple features of the offer (country, region, board, stars,
price band, length, guest rating, month). For each feature value the model keeps how
often you liked it (❤️ counts twice) versus rejected it, and turns that into a weight:

    w = ln((likes + a·p) / (nopes + a·(1-p))) − ln(p / (1-p))

where p is your overall like share and a = 2 a prior strength, so one swipe moves a
weight only a little and a value you like as often as everything else gets 0.
The match of a new offer is a logistic of the weighted sum (50 = no opinion yet).

The card order mixes that match with value (how much cheaper than usual) and guest
rating; the more you swipe, the more the match counts. Every few cards one is an
"explore" pick from a country you have not rated yet, so the model does not lock in.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.planner.schemas import MEAL_LABELS_PL

DIMENSIONS: dict[str, float] = {
    "country": 1.0,
    "region": 0.6,
    "board": 0.8,
    "stars": 0.6,
    "price": 0.7,
    "nights": 0.4,
    "rating": 0.5,
    "month": 0.3,
}
PRIOR = 2.0
LOVE_WEIGHT = 2.0
FULL_TRUST_SWIPES = 25  # from here the match counts fully in the card order

MONTHS_PL = [
    "styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
    "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień",
]
PRICE_BANDS = [(2500, "do 2 500 zł/os"), (3500, "2 500–3 500 zł/os"), (5000, "3 500–5 000 zł/os"),
               (7000, "5 000–7 000 zł/os"), (math.inf, "ponad 7 000 zł/os")]


def _price_band(pp: float) -> str:
    for limit, label in PRICE_BANDS:
        if pp < limit:
            return label
    return PRICE_BANDS[-1][1]


def offer_features(o: Any, value_pct: float | None = None) -> dict[str, Any]:
    """Feature values of an Offer row (strings) plus a few numbers kept for display."""
    stars = float(o.hotel_stars) if o.hotel_stars is not None else None
    rating = float(o.hotel_rating) if o.hotel_rating is not None else None
    nights = int(o.duration_nights or 0)
    pp = float(o.price_per_person)
    feats: dict[str, Any] = {
        "country": o.country or "",
        "region": f"{o.country} / {o.region}" if o.region else "",
        "board": o.meal_type or "",
        "stars": f"{int(stars)}★" if stars else "",
        "price": _price_band(pp),
        "nights": "do 5 nocy" if nights <= 5 else ("tydzień" if nights <= 8 else "dłużej niż tydzień"),
        "rating": "" if rating is None else ("opinie poniżej 8" if rating < 8 else ("opinie 8–9" if rating < 9 else "opinie 9+")),
        "month": MONTHS_PL[o.departure_date.month - 1] if o.departure_date else "",
        # numbers, not used as categories
        "_price_pp": pp,
        "_value_pct": value_pct,
        "_hotel": o.hotel_name,
    }
    return feats


def label(dim: str, value: str) -> str:
    if dim == "board":
        return MEAL_LABELS_PL.get(value, value)
    if dim == "region":
        return value.split(" / ", 1)[-1]
    if dim == "stars":
        return f"hotele {value}"
    if dim == "month":
        return f"wyjazdy w {_month_loc(value)}"
    return value


def _month_loc(m: str) -> str:
    loc = {
        "styczeń": "styczniu", "luty": "lutym", "marzec": "marcu", "kwiecień": "kwietniu",
        "maj": "maju", "czerwiec": "czerwcu", "lipiec": "lipcu", "sierpień": "sierpniu",
        "wrzesień": "wrześniu", "październik": "październiku", "listopad": "listopadzie",
        "grudzień": "grudniu",
    }
    return loc.get(m, m)


@dataclass
class Swipe:
    decision: str  # nope | like | love
    features: dict[str, Any]


@dataclass
class TasteModel:
    swipes: int = 0
    likes: float = 0.0
    nopes: int = 0
    # dim -> value -> [likes, nopes]
    counts: dict[str, dict[str, list[float]]] = field(default_factory=lambda: defaultdict(dict))

    @property
    def like_share(self) -> float:
        total = self.likes + self.nopes
        return 0.5 if total == 0 else min(0.9, max(0.1, self.likes / total))

    @property
    def trust(self) -> float:
        return min(1.0, self.swipes / FULL_TRUST_SWIPES)

    def weight(self, dim: str, value: str) -> float:
        if not value:
            return 0.0
        c = self.counts.get(dim, {}).get(value)
        if not c:
            return 0.0
        p = self.like_share
        w = math.log((c[0] + PRIOR * p) / (c[1] + PRIOR * (1 - p))) - math.log(p / (1 - p))
        return max(-2.5, min(2.5, w))

    def seen(self, dim: str, value: str) -> int:
        c = self.counts.get(dim, {}).get(value)
        return 0 if not c else int(round(c[0] + c[1]))

    def match(self, feats: dict[str, Any]) -> float:
        """0-100; 50 = no opinion."""
        s = sum(DIMENSIONS[d] * self.weight(d, feats.get(d) or "") for d in DIMENSIONS)
        return 100.0 / (1.0 + math.exp(-0.9 * s))

    def contributions(self, feats: dict[str, Any]) -> list[tuple[str, str, float]]:
        out = []
        for d, dw in DIMENSIONS.items():
            v = feats.get(d) or ""
            w = self.weight(d, v)
            if v and w:
                out.append((d, v, dw * w))
        return sorted(out, key=lambda x: abs(x[2]), reverse=True)


def build_model(swipes: list[Swipe]) -> TasteModel:
    m = TasteModel()
    for s in swipes:
        liked = s.decision in ("like", "love")
        amount = LOVE_WEIGHT if s.decision == "love" else 1.0
        m.swipes += 1
        if liked:
            m.likes += amount
        else:
            m.nopes += 1
        for d in DIMENSIONS:
            v = s.features.get(d) or ""
            if not v:
                continue
            c = m.counts[d].setdefault(v, [0.0, 0.0])
            if liked:
                c[0] += amount
            else:
                c[1] += 1
    return m


# --- ranking ----------------------------------------------------------------------------------


@dataclass
class Candidate:
    key: Any  # anything identifying the offer
    feats: dict[str, Any]
    value_pct: float | None
    value_amount_pp: float | None
    rating: float | None
    hotel_key: str
    score: float = 0.0
    match: float = 50.0
    explore: bool = False
    why: list[str] = field(default_factory=list)


def value_score(pct: float | None) -> float:
    if pct is None:
        return 20.0
    return max(0.0, min(40.0, pct)) / 40.0 * 100.0


def score(c: Candidate, m: TasteModel) -> float:
    c.match = m.match(c.feats)
    rating = (c.rating * 10.0) if c.rating is not None else 60.0
    taste = 50.0 + m.trust * (c.match - 50.0)
    c.score = 0.40 * value_score(c.value_pct) + 0.15 * rating + 0.45 * taste
    return c.score


def _pln(v: float) -> str:
    return f"{v:,.0f}".replace(",", " ") + " zł"


def explain(c: Candidate, m: TasteModel) -> list[str]:
    why: list[str] = []
    if c.value_pct is not None and c.value_pct >= 5:
        amount = f" (−{_pln(c.value_amount_pp)}/os)" if c.value_amount_pp else ""
        why.append(f"{c.value_pct:.0f}% taniej niż zwykle{amount}")
    if c.explore:
        why.append(f"Coś nowego do sprawdzenia: {c.feats.get('country')}")
    contrib = m.contributions(c.feats)
    pos = [(d, v) for d, v, w in contrib if w >= 0.35 and m.seen(d, v) >= 2][:2]
    if pos:
        why.append("Pasuje do Twoich polubień: " + ", ".join(label(d, v) for d, v in pos))
    neg = [(d, v) for d, v, w in contrib if w <= -0.6 and m.seen(d, v) >= 2][:1]
    if neg:
        d, v = neg[0]
        why.append(f"Zwykle odrzucasz: {label(d, v)}")
    if c.rating is not None and c.rating >= 8.5 and len(why) < 3:
        why.append(f"Świetne opinie: {c.rating:.1f}/10".replace(".", ","))
    return why[:4]


def order(cands: list[Candidate], m: TasteModel, limit: int, explore_every: int = 4) -> list[Candidate]:
    """Best first, one card per hotel, at most 2 per country in a batch, and every
    ``explore_every``-th card a good deal from a country not rated yet."""
    for c in cands:
        score(c, m)
    ranked = sorted(cands, key=lambda c: c.score, reverse=True)
    unexplored = sorted(
        (c for c in cands if m.seen("country", c.feats.get("country") or "") == 0),
        key=lambda c: (value_score(c.value_pct), c.rating or 0), reverse=True,
    )
    out: list[Candidate] = []
    hotels: set[str] = set()
    per_country: dict[str, int] = defaultdict(int)

    def ok(c: Candidate, cap: int) -> bool:
        return c.hotel_key not in hotels and per_country[c.feats.get("country") or ""] < cap

    def take(c: Candidate) -> None:
        out.append(c)
        hotels.add(c.hotel_key)
        per_country[c.feats.get("country") or ""] += 1

    for cap in (2, 4, 10**6):
        ri = ui = 0
        while len(out) < limit:
            want_explore = m.swipes >= 3 and (len(out) + 1) % explore_every == 0
            picked = None
            if want_explore:
                while ui < len(unexplored) and not ok(unexplored[ui], cap):
                    ui += 1
                if ui < len(unexplored):
                    picked = unexplored[ui]
                    picked.explore = True
            if picked is None:
                while ri < len(ranked) and not ok(ranked[ri], cap):
                    ri += 1
                if ri >= len(ranked):
                    break
                picked = ranked[ri]
            take(picked)
        if len(out) >= limit:
            break
    for c in out:
        c.why = explain(c, m)
    return out


def summary(m: TasteModel) -> list[dict]:
    """Per dimension: what you like and what you reject, strongest first."""
    titles = {
        "country": "Kraje", "region": "Regiony", "board": "Wyżywienie", "stars": "Standard",
        "price": "Cena", "nights": "Długość", "rating": "Opinie", "month": "Termin",
    }
    out = []
    for d in DIMENSIONS:
        values = []
        for v, (likes, nopes) in m.counts.get(d, {}).items():
            if m.seen(d, v) < 2:  # one swipe says little; don't show it as "your taste"
                continue
            w = m.weight(d, v)
            values.append({
                "value": v, "label": label(d, v) if d != "stars" else v,
                "likes": round(likes), "nopes": int(nopes), "weight": round(w, 2),
            })
        liked = sorted((x for x in values if x["weight"] >= 0.25), key=lambda x: -x["weight"])[:4]
        disliked = sorted((x for x in values if x["weight"] <= -0.25), key=lambda x: x["weight"])[:3]
        if liked or disliked:
            out.append({"dimension": d, "title": titles[d], "liked": liked, "disliked": disliked})
    return out
