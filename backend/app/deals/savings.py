"""„Ile zaoszczędzę, jeśli zmienię warunki?” for one offer.

Looks only at real offers we have stored for the SAME hotel and the SAME party
(adults, children, family pricing key, transport) that are still available and
were seen at the agency recently. Nothing is estimated: every option points at
a concrete offer the user can open.

Each option changes one thing at a time, so the user sees what they trade for
the money:

- ``date``     same airport, length and board, departure a few days earlier/later,
- ``airport``  same date, length and board, another Polish airport,
- ``agency``   exactly the same trip sold cheaper by another agency,
- ``board``    a cheaper, lower board (said plainly), or a better board for a
               small extra cost (``upgrade``),
- ``nights``   a longer/shorter stay, only when a night comes out cheaper,
- ``combo``    date and/or airport and/or agency together, only when that saves
               clearly more than the best single change.

``date_strip`` is the hotel's price for the same conditions on the days around
the chosen departure, cheapest agency per day.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.deals.conditions import MEAL_LABELS
from app.planner.explain import PROVIDER_LABELS

DATE_WINDOW_DAYS = 14
STRIP_DAYS = 7
NIGHTS_WINDOW = 3
# An offer not seen at the agency for this long may be sold out: not offered as a saving.
FRESH_FOR = timedelta(hours=48)
MIN_SAVING_PLN = Decimal("30")
MIN_SAVING_PCT = Decimal("0.01")
# A night has to be at least this much cheaper before a longer/shorter stay is suggested.
MIN_NIGHT_SAVING_PCT = Decimal("0.05")
# Better board is suggested when it costs at most this much more per person.
UPGRADE_MAX_PCT = Decimal("0.12")
UPGRADE_MAX_PLN = Decimal("400")
# A closer departure day wins when it saves at least (100% - this) of the best day.
NEAR_BEST_PCT = Decimal("0.15")
# A combination is shown only when it beats the best single change by this much.
COMBO_EXTRA_PLN = Decimal("50")

MEAL_RANK = {
    "self_catering": 0,
    "bed_and_breakfast": 1,
    "half_board": 2,
    "full_board": 3,
    "all_inclusive": 4,
}


def _pln(value: Decimal | float) -> str:
    return f"{abs(Decimal(value)):,.0f} zł".replace(",", " ")


def _days(n: int) -> str:
    n = abs(n)
    return "1 dzień" if n == 1 else f"{n} dni"


def _nights(n: int) -> str:
    if n == 1:
        return "1 noc"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} noce"
    return f"{n} nocy"


def _people(n: int) -> str:
    if n == 1:
        return "1 osobę"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} osoby"
    return f"{n} osób"


def _meal(meal: str) -> str:
    return MEAL_LABELS.get(meal, meal).lower() if meal != "all_inclusive" else "All inclusive"


def _agency(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider)


_LOCATIVE = {"itaka": "Itace", "grecos": "Grecosie"}


def _in_agency(provider: str) -> str:
    """"w Itace", "w TUI"."""
    return f"w {_LOCATIVE.get(provider, _agency(provider))}"


def _people_count(o: Any) -> int:
    return max(int(o.adults or 0) + int(o.children or 0), 1)


def _changes(base: Any, o: Any) -> dict[str, bool]:
    return {
        "date": o.departure_date != base.departure_date,
        "airport": canonical_airport(o.departure_city) != canonical_airport(base.departure_city),
        "nights": o.duration_nights != base.duration_nights,
        "board": o.meal_type != base.meal_type,
        "agency": o.provider != base.provider,
    }


def _offer_item(base: Any, o: Any) -> dict:
    return {
        "id": str(o.id),
        "provider": o.provider,
        "departure_date": o.departure_date.isoformat(),
        "return_date": o.return_date.isoformat(),
        "departure_city": o.departure_city,
        "duration_nights": o.duration_nights,
        "meal_type": o.meal_type,
        "price_per_person": float(o.price_per_person),
        "price_total": float(o.price_total),
        "outbound_time": o.outbound_time,
        "return_time": o.return_time,
        "offer_url": o.offer_url,
        "last_seen_at": o.last_seen_at.isoformat() if o.last_seen_at else None,
    }


def _change_words(base: Any, o: Any, ch: dict[str, bool]) -> list[str]:
    """Short Polish phrases for what changes, in a fixed order."""
    words: list[str] = []
    if ch["date"]:
        shift = (o.departure_date - base.departure_date).days
        words.append(f"wylot {_days(shift)} {'później' if shift > 0 else 'wcześniej'} ({o.departure_date:%d.%m})")
    if ch["airport"]:
        words.append(f"wylot z: {canonical_airport(o.departure_city)}")
    if ch["nights"]:
        words.append(f"{_nights(o.duration_nights)} zamiast {base.duration_nights}")
    if ch["board"]:
        words.append(f"{_meal(o.meal_type)} zamiast: {_meal(base.meal_type)}")
    if ch["agency"]:
        words.append(_in_agency(o.provider))
    return words


def _option(kind: str, base: Any, o: Any, title: str, explain: str) -> dict:
    diff_pp = Decimal(o.price_per_person) - Decimal(base.price_per_person)
    diff_total = Decimal(o.price_total) - Decimal(base.price_total)
    per_night_base = Decimal(base.price_per_person) / max(base.duration_nights, 1)
    per_night = Decimal(o.price_per_person) / max(o.duration_nights, 1)
    ch = _changes(base, o)
    return {
        "kind": kind,
        "title": title,
        "explain": explain,
        "changes": [k for k, v in ch.items() if v],
        "change_words": _change_words(base, o, ch),
        "saving_per_person": float(-diff_pp),
        "saving_total": float(-diff_total),
        "saving_per_night": float(per_night_base - per_night),
        "offer": _offer_item(base, o),
    }


def _is_saving(base: Any, o: Any) -> bool:
    diff = Decimal(base.price_per_person) - Decimal(o.price_per_person)
    return diff >= MIN_SAVING_PLN and diff >= Decimal(base.price_per_person) * MIN_SAVING_PCT


def _saving_line(base: Any, o: Any) -> str:
    diff_pp = Decimal(base.price_per_person) - Decimal(o.price_per_person)
    diff_total = Decimal(base.price_total) - Decimal(o.price_total)
    people = _people_count(base)
    if people > 1:
        return f"{_pln(diff_pp)} mniej na osobę, razem {_pln(diff_total)} mniej za {_people(people)}"
    return f"{_pln(diff_pp)} mniej"


def _cheapest(rows: Iterable[Any], key=None) -> Any | None:
    rows = list(rows)
    if not rows:
        return None
    return min(rows, key=key or (lambda o: (Decimal(o.price_per_person), o.departure_date)))


def _closest_good_day(base: Any, rows: list[Any]) -> Any | None:
    """Among days that save almost as much as the best one, the closest day wins:
    210 zł a week later is not worth more than 200 zł two days later."""
    if not rows:
        return None
    best = max(Decimal(base.price_per_person) - Decimal(o.price_per_person) for o in rows)
    slack = max(MIN_SAVING_PLN, best * NEAR_BEST_PCT)
    near = [o for o in rows if Decimal(base.price_per_person) - Decimal(o.price_per_person) >= best - slack]
    return min(near, key=lambda o: (abs((o.departure_date - base.departure_date).days), Decimal(o.price_per_person)))


def _date_strip(base: Any, rows: list[Any]) -> list[dict]:
    """Cheapest price per departure day for exactly the user's conditions (any agency)."""
    same_cond = [
        o
        for o in rows
        if o.duration_nights == base.duration_nights
        and o.meal_type == base.meal_type
        and canonical_airport(o.departure_city) == canonical_airport(base.departure_city)
        and abs((o.departure_date - base.departure_date).days) <= STRIP_DAYS
    ]
    by_day: dict[date, Any] = {}
    for o in same_cond:
        cur = by_day.get(o.departure_date)
        if cur is None or Decimal(o.price_per_person) < Decimal(cur.price_per_person):
            by_day[o.departure_date] = o
    # The user's own day always shows the user's own offer price, so the strip and the
    # header never disagree; a cheaper agency on the same day shows up as an "agency" option.
    by_day[base.departure_date] = base
    if len(by_day) < 2:
        return []
    base_price = Decimal(base.price_per_person)
    return [
        {
            "date": d.isoformat(),
            "offer_id": str(o.id),
            "provider": o.provider,
            "price_per_person": float(o.price_per_person),
            "diff_per_person": float(Decimal(o.price_per_person) - base_price),
            "is_current": o is base,
        }
        for d, o in sorted(by_day.items())
    ]


async def _same_hotel_rows(session: AsyncSession, offer: Any) -> list[Any]:
    from app.models.offer import Offer

    now = datetime.now(UTC)
    hotel_match = (
        # hotel_code is each agency's own id (ITAKA supplierObjectId, Anex hotelInc...), so it
        # only identifies the hotel within one provider; across agencies the name decides.
        or_(
            and_(Offer.provider == offer.provider, Offer.hotel_code == offer.hotel_code),
            func.lower(Offer.hotel_name) == offer.hotel_name.lower(),
        )
        if offer.hotel_code
        else func.lower(Offer.hotel_name) == offer.hotel_name.lower()
    )
    rows = (
        await session.execute(
            select(Offer).where(
                Offer.id != offer.id,
                Offer.is_available.is_(True),
                Offer.last_seen_at >= now - FRESH_FOR,
                Offer.departure_date > now.date(),
                Offer.country == offer.country,
                hotel_match,
                Offer.adults == offer.adults,
                Offer.children == offer.children,
                Offer.party_key == (offer.party_key or ""),
                Offer.transport_type == offer.transport_type,
                Offer.departure_date.between(
                    offer.departure_date - timedelta(days=DATE_WINDOW_DAYS),
                    offer.departure_date + timedelta(days=DATE_WINDOW_DAYS),
                ),
                Offer.duration_nights.between(
                    offer.duration_nights - NIGHTS_WINDOW, offer.duration_nights + NIGHTS_WINDOW
                ),
            )
        )
    ).scalars().all()
    return list(rows)


def build_savings(offer: Any, rows: list[Any]) -> dict:
    """Pure part of :func:`find_savings` (rows = other offers of the same hotel and party)."""
    base_price = Decimal(offer.price_per_person)
    only: dict[str, list[Any]] = {k: [] for k in ("date", "airport", "nights", "board", "agency")}
    combos: list[Any] = []
    for o in rows:
        ch = _changes(offer, o)
        changed = [k for k, v in ch.items() if v]
        if not changed:
            continue  # same trip, same agency (e.g. another room) – not a change of conditions
        core = [k for k in changed if k != "agency"]
        if len(core) == 1:
            only[core[0]].append(o)
        elif not core:
            only["agency"].append(o)
        # Combinations only trade day, airport and agency: a lower board or another length
        # is a different holiday and keeps its own row with its own warning.
        if core and set(core) <= {"date", "airport"} and (len(core) > 1 or ch["agency"]):
            combos.append(o)

    options: list[dict] = []

    # Date: best saving earlier and later, separately (closest day wins a tie).
    for sign, word in ((1, "później"), (-1, "wcześniej")):
        cands = [o for o in only["date"] if (o.departure_date - offer.departure_date).days * sign > 0]
        best = _closest_good_day(offer, [o for o in cands if _is_saving(offer, o)])
        if best is not None:
            shift = (best.departure_date - offer.departure_date).days
            where = " " + _in_agency(best.provider) if best.provider != offer.provider else ""
            options.append(
                _option(
                    "date",
                    offer,
                    best,
                    f"Wylot {_days(shift)} {word}",
                    f"Ten sam hotel, lotnisko, {_nights(offer.duration_nights)} i wyżywienie, "
                    f"tylko wylot {best.departure_date:%d.%m} zamiast {offer.departure_date:%d.%m}{where}: "
                    f"{_saving_line(offer, best)}.",
                )
            )

    best = _cheapest(o for o in only["airport"] if _is_saving(offer, o))
    if best is not None:
        city = canonical_airport(best.departure_city)
        options.append(
            _option(
                "airport",
                offer,
                best,
                f"Wylot z: {city}",
                f"Ten sam termin, długość i wyżywienie, ale wylot z lotniska {city} zamiast "
                f"{canonical_airport(offer.departure_city)}: {_saving_line(offer, best)}. "
                "Doliczy się dojazd na to lotnisko.",
            )
        )

    best = _cheapest(o for o in only["agency"] if _is_saving(offer, o))
    if best is not None:
        options.append(
            _option(
                "agency",
                offer,
                best,
                f"Ta sama wycieczka {_in_agency(best.provider)}",
                f"Ten sam hotel, termin, lotnisko, długość i wyżywienie kupione {_in_agency(best.provider)} "
                f"zamiast {_in_agency(offer.provider)}: {_saving_line(offer, best)}. "
                "Sprawdź pokój i godziny lotów, bo biura mogą się w nich różnić.",
            )
        )

    base_rank = MEAL_RANK.get(offer.meal_type)
    if base_rank is not None:
        lower = [
            o for o in only["board"]
            if MEAL_RANK.get(o.meal_type, 99) < base_rank and _is_saving(offer, o)
        ]
        # The smallest step down first, then the price: losing all-inclusive for
        # breakfasts is a different holiday than losing it for half board.
        best = _cheapest(lower, key=lambda o: (-MEAL_RANK[o.meal_type], Decimal(o.price_per_person)))
        if best is not None:
            options.append(
                _option(
                    "board",
                    offer,
                    best,
                    f"{_meal(best.meal_type)[:1].upper()}{_meal(best.meal_type)[1:]} zamiast: {_meal(offer.meal_type)}",
                    f"Ten sam termin i lotnisko, ale niższe wyżywienie ({_meal(best.meal_type)}): "
                    f"{_saving_line(offer, best)}. Na miejscu dojdą koszty jedzenia i napojów, "
                    "więc to opłaca się tylko, jeśli i tak chcesz jadać poza hotelem.",
                )
            )
        cap = min(base_price * UPGRADE_MAX_PCT, UPGRADE_MAX_PLN)
        higher = [
            o for o in only["board"]
            if MEAL_RANK.get(o.meal_type, -1) > base_rank
            and Decimal(o.price_per_person) - base_price <= cap
        ]
        best = _cheapest(higher, key=lambda o: (-MEAL_RANK[o.meal_type], Decimal(o.price_per_person)))
        if best is not None:
            extra = Decimal(best.price_per_person) - base_price
            cost = "w tej samej cenie" if extra < 1 else (
                f"za {_pln(extra)} więcej na osobę" if extra > 0 else f"i {_pln(extra)} taniej na osobę"
            )
            options.append(
                _option(
                    "upgrade",
                    offer,
                    best,
                    f"Lepsze wyżywienie: {_meal(best.meal_type)}",
                    f"Ten sam termin i lotnisko, a {_meal(best.meal_type)} {cost}. "
                    "Zwykle wychodzi taniej niż jedzenie i napoje dokupowane na miejscu.",
                )
            )

    base_night = base_price / max(offer.duration_nights, 1)
    nights_ok = [
        o for o in only["nights"]
        if Decimal(o.price_per_person) / max(o.duration_nights, 1) <= base_night * (1 - MIN_NIGHT_SAVING_PCT)
    ]
    best = _cheapest(nights_ok, key=lambda o: Decimal(o.price_per_person) / max(o.duration_nights, 1))
    if best is not None:
        night = Decimal(best.price_per_person) / max(best.duration_nights, 1)
        diff = Decimal(best.price_per_person) - base_price
        total = "w tej samej cenie" if abs(diff) < 1 else (
            f"całość {_pln(diff)} {'więcej' if diff > 0 else 'mniej'} na osobę"
        )
        longer = best.duration_nights > offer.duration_nights
        options.append(
            _option(
                "nights",
                offer,
                best,
                f"{_nights(best.duration_nights)} zamiast {offer.duration_nights}",
                f"Ten sam hotel i lotnisko, {'dłuższy' if longer else 'krótszy'} pobyt: noc wychodzi "
                f"{_pln(night)} zamiast {_pln(base_night)} na osobę, {total}.",
            )
        )

    singles = [o for o in options if o["kind"] in ("date", "airport", "agency")]
    best_single = max((Decimal(str(o["saving_per_person"])) for o in singles), default=Decimal(0))
    best = _cheapest(o for o in combos if _is_saving(offer, o))
    if best is not None and base_price - Decimal(best.price_per_person) >= best_single + COMBO_EXTRA_PLN:
        words = _change_words(offer, best, _changes(offer, best))
        options.append(
            _option(
                "combo",
                offer,
                best,
                "Najtaniej, jeśli zmienisz kilka rzeczy",
                f"Ten sam hotel, {_nights(offer.duration_nights)} i wyżywienie, ale {', '.join(words)}: "
                f"{_saving_line(offer, best)}.",
            )
        )

    # Like-for-like changes first (same holiday, other day/airport/agency); a lower board
    # or a shorter stay is a different holiday, so it never leads even when it saves more.
    savings = sorted(
        (o for o in options if o["kind"] != "upgrade" and o["saving_per_person"] > 0),
        key=lambda o: (o["kind"] in ("board", "nights"), -o["saving_per_person"]),
    )
    extras = [o for o in options if o not in savings]

    people = _people_count(offer)
    if savings:
        top = savings[0]
        total = f" ({_pln(top['saving_total'])} za {_people(people)})" if people > 1 else ""
        summary = (
            f"Najwięcej zaoszczędzisz: {', '.join(top['change_words'])} – "
            f"{_pln(top['saving_per_person'])} na osobę{total}."
        )
    elif rows:
        summary = (
            f"Lepiej nie będzie: przy podobnych warunkach (±{DATE_WINDOW_DAYS} dni, inne lotniska i biura) "
            "nie mamy tańszego wariantu tego hotelu."
        )
    else:
        summary = "Nie mamy innych aktualnych wariantów tego hotelu, więc nie ma z czym porównać."

    return {
        "summary": summary,
        "options": savings + extras,
        "date_strip": _date_strip(offer, rows),
        "compared": len(rows),
        "people": people,
        "window_days": DATE_WINDOW_DAYS,
        "fresh_hours": int(FRESH_FOR.total_seconds() // 3600),
    }


async def find_savings(session: AsyncSession, offer: Any) -> dict:
    return build_savings(offer, await _same_hotel_rows(session, offer))
