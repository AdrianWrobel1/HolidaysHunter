"""Hotel reviews condensed into pros and cons, from the ratings the providers publish.

Only real data: the overall guest score and review count each provider shows, plus ITAKA's
per-category scores (rooms, food, staff, beach, ...). The same hotel sold by several providers is
matched by name and country, so an offer from one provider can show another provider's ratings.
No text is generated or guessed: with no data the answer says so.
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from app.enrichment.locations import fold
from app.models.offer import Offer

CATEGORY_LABELS = {
    "room": "Pokoje",
    "foodService": "Jedzenie",
    "staff": "Obsługa",
    "animations": "Animacje",
    "location": "Lokalizacja",
    "beach": "Plaża",
    "highlights": "Atrakcje w okolicy",
    "qualityByPrice": "Stosunek jakości do ceny",
    "comfort": "Komfort",
}
SOURCE_LABELS = {
    "itaka": "ITAKA",
    "rainbow": "Rainbow",
    "wakacje_pl": "Wakacje.pl",
    "tripadvisor": "TripAdvisor (przez TUI)",
    "trustyou": "TrustYou (przez Exim Tours)",
    "anex": "Anex Tour",
}

# Lowercase accented letters seen in hotel names -> plain letters (same result as fold()).
_ACCENTED = "ąćęłńóśźżáàâäãåéèêëíìîïñòôöõúùûüçýÿšžčřďťňőű"
_PLAIN = "acelnoszzaaaaaaeeeeiiiinoooouuuucyyszcrdtnou"

PRO_SCORE = 8.5
CON_SCORE = 7.0
FEW_REVIEWS = 20
DISAGREEMENT = 1.5


def hotel_key(name: str | None) -> str:
    """"Sentido Akassia Beach (ex. LTI Akassia Beach)" -> "sentido akassia beach"."""
    text = re.sub(r"\(.*?\)", " ", name or "")
    words = [w for w in fold(text).split() if w not in {"hotel", "resort", "spa", "and"}]
    return " ".join(words)


async def _same_hotel_offers(session: AsyncSession, offer: Offer) -> list[Offer]:
    key = hotel_key(offer.hotel_name)
    longest_word = max(key.split(), key=len, default="")
    stmt = (
        select(Offer)
        .options(lazyload(Offer.price_history))
        .where(Offer.country == offer.country, Offer.hotel_rating.is_not(None))
    )
    if len(longest_word) >= 3:
        # Compare folded to folded: "Méditerranée" must match the key word "mediterranee".
        folded_name = func.translate(func.lower(Offer.hotel_name), _ACCENTED, _PLAIN)
        stmt = stmt.where(folded_name.like(f"%{longest_word}%"))
    candidates = (await session.execute(stmt)).scalars().all()
    return [o for o in candidates if hotel_key(o.hotel_name) == key] or (
        [offer] if offer.hotel_rating is not None else []
    )


def build_review_summary(offers: list[Offer]) -> dict:
    """Pure function: newest rating per review source -> sources, combined score, pros, cons."""
    newest: dict[str, Offer] = {}
    for o in offers:
        source = o.review_source or o.provider
        if o.hotel_rating is None:
            continue
        if source not in newest or o.last_seen_at > newest[source].last_seen_at:
            newest[source] = o

    sources = []
    for source, o in sorted(newest.items()):
        details = o.review_details or {}
        sources.append({
            "source": source,
            "label": SOURCE_LABELS.get(source, source),
            "rating": float(o.hotel_rating),
            "review_count": o.review_count,
            "positive_pct": details.get("positive_pct"),
            "categories": {
                k: {"label": CATEGORY_LABELS.get(k, k), "score": v}
                for k, v in (details.get("categories") or {}).items()
            },
            "seen_at": o.last_seen_at.isoformat() if o.last_seen_at else None,
        })

    if not sources:
        return {
            "has_data": False, "rating": None, "review_count": None, "sources": [],
            "pros": [], "cons": [],
            "note": "Żadne biuro nie pokazuje ocen gości dla tego hotelu.",
        }

    counted = [s for s in sources if s["review_count"]]
    if counted:
        total = sum(s["review_count"] for s in counted)
        rating = sum(s["rating"] * s["review_count"] for s in counted) / total
    else:
        total = None
        rating = sum(s["rating"] for s in sources) / len(sources)

    pros: list[str] = []
    cons: list[str] = []

    for s in sources:
        count = f"{s['review_count']} opinii, " if s["review_count"] else ""
        if s["rating"] >= PRO_SCORE:
            pros.append(f"Wysoka ocena gości: {s['rating']:.1f}/10 ({count}{s['label']})")
        elif s["rating"] <= CON_SCORE:
            cons.append(f"Słaba ocena gości: {s['rating']:.1f}/10 ({count}{s['label']})")
        pct = s["positive_pct"]
        if pct is not None and pct >= 90:
            pros.append(f"{pct}% pozytywnych opinii ({s['label']})")
        elif pct is not None and pct <= 70:
            cons.append(f"Tylko {pct}% pozytywnych opinii ({s['label']})")

    categories = next((s["categories"] for s in sources if s["categories"]), {})
    ranked = sorted(categories.values(), key=lambda c: c["score"], reverse=True)
    for c in ranked:
        if c["score"] >= PRO_SCORE:
            pros.append(f"{c['label']}: {c['score']:.1f}/10")
    weak = [c for c in reversed(ranked) if c["score"] <= CON_SCORE]
    if not weak and ranked and ranked[-1]["score"] < PRO_SCORE - 0.5:
        weak = [ranked[-1]]  # always name the weakest area when it is clearly below the rest
    for c in weak:
        cons.append(f"{c['label']}: {c['score']:.1f}/10" + (
            " (najsłabiej oceniane)" if c is ranked[-1] else ""
        ))

    if total is not None and total < FEW_REVIEWS:
        cons.append(f"Mało opinii ({total}), ocena mało wiarygodna")
    scores = [s["rating"] for s in sources]
    if len(scores) > 1 and max(scores) - min(scores) >= DISAGREEMENT:
        cons.append(
            f"Oceny w biurach się różnią ({min(scores):.1f}–{max(scores):.1f}/10), warto doczytać opinie"
        )

    return {
        "has_data": True,
        "rating": round(rating, 1),
        "review_count": total,
        "sources": sources,
        "pros": pros,
        "cons": cons,
        "note": None if categories else (
            "Szczegółowe oceny (pokoje, jedzenie, plaża) publikuje tylko ITAKA; "
            "dla tego hotelu są tylko oceny ogólne."
        ),
    }


async def review_summary(session: AsyncSession, offer: Offer) -> dict:
    return build_review_summary(await _same_hotel_offers(session, offer))
