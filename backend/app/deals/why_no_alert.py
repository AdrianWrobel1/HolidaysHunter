"""'Why didn't I get an alert?' for one saved search (TravelProfile).

Walks the same steps the alert engine (app.deals.alerts) takes and says where the
offers drop out: no offers match the filters, none is cheap enough for the chosen
alert level, the good ones failed the price checks, or they were already sent.
It also names the filter that blocks the most offers and the near misses.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Filters that can be relaxed one at a time, with the profile fields they use.
FILTERS: list[tuple[str, tuple[str, ...]]] = [
    ("region", ("regions",)),
    ("lotnisko wylotu", ("departure_cities",)),
    ("termin", ("date_from", "date_to")),
    ("długość pobytu", ("duration_min", "duration_max")),
    ("budżet", ("budget_min", "budget_max")),
    ("liczba osób", ("adults", "children")),
    ("gwiazdki", ("hotel_stars_min",)),
    ("ocena hotelu", ("hotel_rating_min",)),
    ("minimalna oszczędność", ("min_value_pct",)),
    ("wyżywienie", ("meal_types",)),
    ("biuro", ("providers",)),
    ("transport", ("transport_types",)),
]

PROFILE_FIELDS = (
    "is_active", "countries", "regions", "departure_cities", "date_from", "date_to",
    "duration_min", "duration_max", "budget_min", "budget_max", "adults", "children",
    "hotel_stars_min", "hotel_rating_min", "min_value_pct", "meal_types", "providers",
    "transport_types",
)

POLICY_NAMES = {
    "MUST_SEE_ONLY": "tylko super okazje",
    "HIGH_AND_MUST_SEE": "dobre ceny i lepsze",
    "ALL_ALERTS": "wszystkie pasujące",
    "DAILY_DIGEST": "podsumowanie dzienne",
}


def _relaxed(profile: Any, fields: tuple[str, ...]) -> SimpleNamespace:
    data = {f: getattr(profile, f, None) for f in PROFILE_FIELDS}
    for f in fields:
        data[f] = None
    data["is_active"] = True
    return SimpleNamespace(**data)


def _offer_brief(o: Any, min_score: int | None) -> dict:
    return {
        "id": str(o.id),
        "hotel_name": o.hotel_name,
        "departure_date": o.departure_date.isoformat(),
        "departure_city": o.departure_city,
        "duration_nights": o.duration_nights,
        "price_per_person": float(o.price_per_person),
        "deal_score": o.deal_score,
        "missing_points": (min_score - o.deal_score) if (min_score is not None and o.deal_score is not None) else None,
    }


async def explain_profile(session: AsyncSession, profile: Any, now: datetime | None = None) -> dict:
    from app.deals.alerts import _ignored_offer_ids, package_key
    from app.deals.validation import validate_offer
    from app.models.alert_event import AlertEvent
    from app.models.offer import Offer
    from app.models.saved_search_notification import SavedSearchNotification
    from app.services.app_settings_service import load_alert_settings, policy_min_score
    from app.services.scoring_service import offer_matches_profile

    now = now or datetime.now(UTC)
    cfg = await load_alert_settings(session)
    min_score = policy_min_score(profile.notification_policy, cfg)

    last = (
        await session.execute(
            select(AlertEvent.triggered_at, AlertEvent.message)
            .where(AlertEvent.profile_id == profile.id)
            .order_by(AlertEvent.triggered_at.desc())
            .limit(1)
        )
    ).first()

    stmt = select(Offer).where(Offer.is_available.is_(True), Offer.departure_date > now.date())
    if profile.countries:
        stmt = stmt.where(Offer.country.in_(list(profile.countries)))
    pool = (await session.execute(stmt)).scalars().all()

    active = SimpleNamespace(**{**{f: getattr(profile, f, None) for f in PROFILE_FIELDS}, "is_active": True})
    matching = [o for o in pool if offer_matches_profile(o, active)]

    # the filter that, relaxed alone, would let in the most offers
    blockers: list[dict] = []
    if len(matching) < 10:
        for label, fields in FILTERS:
            if not any(getattr(profile, f, None) not in (None, [], "") for f in fields):
                continue
            relaxed = _relaxed(profile, fields)
            extra = sum(1 for o in pool if offer_matches_profile(o, relaxed)) - len(matching)
            if extra > 0:
                blockers.append({"filter": label, "extra_offers": extra})
        blockers.sort(key=lambda b: -b["extra_offers"])

    ignored = await _ignored_offer_ids(session, [o.id for o in matching])
    candidates = [o for o in matching if o.id not in ignored]
    scored = [o for o in candidates if o.deal_score is not None]
    good = [o for o in scored if min_score is not None and o.deal_score >= min_score]
    problems: Counter[str] = Counter()
    valid = []
    for o in good:
        res = validate_offer(o, now=now)
        if res.ok:
            valid.append(o)
        else:
            for p in res.problems:
                problems[p] += 1
    # cheapest price already announced per hotel/date, as the alert engine keeps it
    announced: dict[tuple, Decimal] = {}
    if valid:
        rows = (
            await session.execute(
                select(SavedSearchNotification, Offer)
                .join(Offer, SavedSearchNotification.offer_id == Offer.id)
                .where(SavedSearchNotification.profile_id == profile.id)
            )
        ).all()
        for s, o in rows:
            k = package_key(o)
            price = Decimal(s.last_price_per_person)
            announced[k] = min(announced.get(k, price), price)

    def _pending(o: Any) -> bool:
        """Not announced yet, or cheaper again by enough for a repeat price-drop alert."""
        prev = announced.get(package_key(o))
        if prev is None:
            return True
        drop = prev - Decimal(o.price_per_person)
        if prev <= 0 or drop <= 0:
            return False
        return float(drop / prev * 100) >= cfg.search_min_drop_pct and float(drop) >= cfg.search_min_drop_pln

    fresh = [o for o in valid if _pending(o)]

    steps = [
        {"key": "pool", "label": "Dostępne oferty w wybranych krajach", "count": len(pool)},
        {"key": "matching", "label": "Pasują do filtrów wyszukiwania", "count": len(matching)},
        {"key": "not_ignored", "label": "Bez ofert oznaczonych „Ignoruj”", "count": len(candidates)},
        {"key": "scored", "label": "Mają ocenę ceny (wystarczy danych do porównania)", "count": len(scored)},
        {
            "key": "good",
            "label": f"Ocena ceny co najmniej {min_score}/100" if min_score is not None else "Ocena ceny (alerty wyłączone)",
            "count": len(good),
        },
        {"key": "valid", "label": "Przeszły kontrolę ceny i aktualności", "count": len(valid)},
        {"key": "new", "label": "Nowe albo wyraźnie tańsze niż w ostatnim alercie", "count": len(fresh)},
    ]

    if not profile.is_active:
        verdict = "To wyszukiwanie jest wyłączone, więc nie wysyła alertów."
    elif min_score is None:
        verdict = "Wybrany tryb to podsumowanie dzienne, więc natychmiastowych alertów nie ma."
    elif not pool:
        verdict = "W wybranych krajach nie ma teraz żadnych dostępnych ofert w bazie."
    elif not matching:
        verdict = "Żadna oferta nie pasuje do filtrów."
        if blockers:
            verdict += f" Najwięcej blokuje filtr „{blockers[0]['filter']}” (bez niego: +{blockers[0]['extra_offers']} ofert)."
    elif not scored:
        verdict = "Pasujące oferty nie mają jeszcze oceny ceny: za mało podobnych ofert do porównania."
    elif not good:
        best = max(scored, key=lambda o: o.deal_score)
        verdict = (
            f"Pasuje {len(matching)} ofert, ale żadna nie jest dość tania. "
            f"Najlepsza ma {best.deal_score}/100, a próg to {min_score}/100 ({POLICY_NAMES.get(profile.notification_policy, '')})."
        )
    elif not valid:
        top = problems.most_common(1)[0][0] if problems else "nie przeszły kontroli"
        verdict = f"Dobre oferty są, ale wstrzymaliśmy je przy kontroli ceny: najczęściej „{top}”."
    elif not fresh:
        verdict = "Wszystkie dobre oferty już wysłaliśmy. Kolejny alert przyjdzie, gdy któraś wyraźnie stanieje."
    else:
        verdict = (
            f"{len(fresh)} ofert czeka na wysłanie. Pójdą po najbliższym imporcie, "
            "jeśli Telegram jest włączony i cena się potwierdzi."
        )

    near = sorted(
        (o for o in scored if min_score is not None and o.deal_score < min_score),
        key=lambda o: (-o.deal_score, float(o.price_per_person)),
    )[:3]
    return {
        "profile_id": str(profile.id),
        "profile_name": profile.name,
        "policy": profile.notification_policy,
        "min_score": min_score,
        "verdict": verdict,
        "steps": steps,
        "blockers": blockers[:3],
        "held_reasons": [{"reason": r, "count": c} for r, c in problems.most_common(3)],
        "near_misses": [_offer_brief(o, min_score) for o in near],
        "last_alert_at": last[0].isoformat() if last else None,
        "last_alert": last[1] if last else None,
        "checked_at": now.isoformat(),
    }

