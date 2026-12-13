"""Variant identity: which prices may be compared as "the same trip".

A *variant* is what a buyer actually buys:

    provider + hotel + departure date + nights + departure airport + room + board + party

Providers' own ids are not enough (Wakacje.pl keeps one offerId for every party size and
length, ITAKA issues a new rate id when a rate is re-published), so we derive a stable
``variant_key`` ourselves. Prices are only ever compared within one variant.

Inside one variant the *product* can still change without the price signalling it:
return date, flight times, transport, room code. Those fields form the
``product_fp`` (fingerprint). Every price-history row stores the fingerprint that was
in force; a new fingerprint starts a new history *segment*, and price analytics read
only the current segment. So "cheaper because the flight now leaves at 05:00"
is a product change, not a price drop.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from typing import Any


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _digest(parts: Sequence[Any], length: int) -> str:
    raw = "|".join(_norm(p) for p in parts)
    return hashlib.sha1(raw.encode()).hexdigest()[:length]


def variant_key(
    *,
    provider: str,
    hotel_code: str | None,
    hotel_name: str,
    country: str,
    departure_date: date,
    duration_nights: int,
    departure_city: str,
    meal_type: str,
    adults: int,
    children: int,
    room_code: str | None = None,
    child_ages: Sequence[int] | None = None,
) -> str:
    hotel = hotel_code or f"{hotel_name}@{country}"
    party = f"{adults}+{children}" + (
        ":" + ",".join(str(a) for a in sorted(child_ages)) if child_ages else ""
    )
    return _digest(
        [provider, hotel, departure_date.isoformat(), duration_nights, departure_city,
         room_code or "-", meal_type, party],
        32,
    )


def product_fingerprint(
    *,
    return_date: date | None,
    transport_type: str | None,
    outbound_time: str | None,
    return_time: str | None,
    room_code: str | None,
) -> str:
    return _digest(
        [return_date.isoformat() if return_date else "-", transport_type or "-",
         outbound_time or "-", return_time or "-", room_code or "-"],
        16,
    )


def variant_key_for(obj: Any) -> str:
    """Variant key for an Offer row or a NormalizedOffer."""
    provider = getattr(obj, "provider", "")
    provider = getattr(provider, "value", provider)
    meal = getattr(obj, "meal_type", "")
    meal = getattr(meal, "value", meal)
    return variant_key(
        provider=provider,
        hotel_code=getattr(obj, "hotel_code", None),
        hotel_name=getattr(obj, "hotel_name", ""),
        country=getattr(obj, "country", ""),
        departure_date=obj.departure_date,
        duration_nights=int(obj.duration_nights),
        departure_city=getattr(obj, "departure_city", ""),
        meal_type=meal,
        adults=int(getattr(obj, "adults", 0) or 0),
        children=int(getattr(obj, "children", 0) or 0),
        room_code=getattr(obj, "room_code", None),
        child_ages=getattr(obj, "child_ages", None) or None,
    )


def product_fp_for(obj: Any) -> str:
    """Fingerprint of the product, including its variant identity: a change of board or
    length under the same provider id also starts a new history segment."""
    transport = getattr(obj, "transport_type", None)
    transport = getattr(transport, "value", transport)
    own = product_fingerprint(
        return_date=getattr(obj, "return_date", None),
        transport_type=transport,
        outbound_time=getattr(obj, "outbound_time", None),
        return_time=getattr(obj, "return_time", None),
        room_code=getattr(obj, "room_code", None),
    )
    return _digest([variant_key_for(obj), own], 16)


def current_segment(rows: Sequence[Any], current_fp: str | None) -> list[Any]:
    """Trailing history rows that belong to the current product (fingerprint).

    Rows are sorted by recorded_at. A row without a fingerprint (recorded before
    fingerprints existed) is treated as compatible, so old history is not thrown away.
    """
    if not current_fp:
        return list(rows)
    out: list[Any] = []
    for row in reversed(rows):
        fp = getattr(row, "product_fp", None)
        if fp is not None and fp != current_fp:
            break
        out.append(row)
    out.reverse()
    return out
