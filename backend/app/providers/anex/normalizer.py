"""Anex Tour price row -> NormalizedOffer.

Input is one element of ``prices`` from ``webapi.anextour.com.pl/search`` (see provider.py),
plus what the provider asked for (``_country``, ``_asked_adults``, ``_asked_ages``).
Field meanings, checked live in Dec 2026:

- ``price`` is in the tour's own currency (EUR, ``currencyInc`` 3); ``converted_price`` is
  the same price in the requested currency (PLN, ``CURRENCY=4``) for the whole party:
  777 EUR = 3574.20 zł for 2 adults, as the card shows it.
- ``peopleCount`` is how many people the price is for. The answer has no children's ages
  (the hotel's age brackets only), so the ages are the ones we asked for, and a row priced
  for another head count is rejected.
- ``checkIn``/``checkOut`` are the travel days, ``nights`` the nights,
  ``townFrom.name`` the departure city, ``slug`` the hotel page.
- ``rating`` is the guest score on a 0-10 scale, ``review`` the number of reviews.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.party import Party
from app.hotels.features import anex_features
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.providers.common import money, rating_to_10, resolve_meal_type, stars_or_none, to_decimal
from app.providers.schemas import NormalizedOffer, build_direct_offer_url


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _coord(value: Any) -> float | None:
    number = to_decimal(value)
    return float(number) if number is not None and number != 0 else None


def _stars(raw: dict[str, Any]) -> float | None:
    m = re.match(r"\s*(\d)", str(raw.get("groupStarName") or raw.get("starName") or ""))
    return stars_or_none(m.group(1)) if m else None


class AnexNormalizer(BaseNormalizer):
    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        hotel_name = raw_offer.get("hotelNameEx") or raw_offer.get("hotelName")
        label = f"{raw_offer.get('hotelInc')}:{raw_offer.get('checkIn')}"
        if not hotel_name or raw_offer.get("hotelInc") is None:
            return self.reject(label, "missing hotel")
        departure_date = _day(raw_offer.get("checkIn"))
        return_date = _day(raw_offer.get("checkOut"))
        if departure_date is None or return_date is None:
            return self.reject(label, "missing travel dates")
        nights = raw_offer.get("nights")
        if not isinstance(nights, int) or nights <= 0:
            return self.reject(label, "missing number of nights")
        country = raw_offer.get("_country")
        if not country:
            return self.reject(label, "missing country")

        adults = raw_offer.get("_asked_adults")
        asked_ages = list(raw_offer.get("_asked_ages") or [])
        if not isinstance(adults, int) or adults <= 0:
            return self.reject(label, "unknown number of travellers")
        persons = adults + len(asked_ages)
        if raw_offer.get("peopleCount") != persons:
            return self.reject(
                label, f"priced for {raw_offer.get('peopleCount')} people, asked for {persons}"
            )
        party = Party.from_dict(raw_offer.get("_party"))
        if party is not None and party.ages_on(departure_date) != sorted(asked_ages):
            # Ages are sent as of the first day of the search window; a child with a
            # birthday before departure would be priced at the younger age.
            return self.reject(label, "children's ages differ on the departure day")

        total = to_decimal(raw_offer.get("converted_price"))
        if total is None or total <= 0:
            return self.reject(label, "missing price")

        departure_city = ((raw_offer.get("townFrom") or {}).get("name") or "").strip()
        if not departure_city:
            return self.reject(label, "missing departure city")

        offer_url = build_direct_offer_url(
            Provider.ANEX, label, raw_offer.get("slug") or raw_offer.get("www")
        )
        if not offer_url:
            return self.reject(label, "missing offer link")

        meal_type = resolve_meal_type(raw_offer.get("mealName") or raw_offer.get("groupMealName"))
        external_id = ":".join(
            [
                "anex",
                str(raw_offer.get("hotelInc")),
                departure_date.isoformat(),
                f"{nights}n",
                str((raw_offer.get("townFrom") or {}).get("inc") or departure_city.upper()),
                str(raw_offer.get("mealInc") or meal_type.value),
            ]
        )
        rating = rating_to_10(raw_offer.get("rating"), 10.0)
        reviews = to_decimal(raw_offer.get("review"))

        return NormalizedOffer(
            external_id=external_id,
            provider=Provider.ANEX,
            title=hotel_name,
            country=str(country),
            region=raw_offer.get("regionName") or None,
            city=raw_offer.get("townName") or raw_offer.get("hotelTownName") or None,
            hotel_name=hotel_name,
            hotel_stars=_stars(raw_offer),
            hotel_rating=rating,
            review_count=int(reviews) if rating is not None and reviews is not None else None,
            review_source="anex" if rating is not None else None,
            departure_date=departure_date,
            return_date=return_date,
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=len(asked_ages),
            child_ages=sorted(asked_ages) or None,
            meal_type=meal_type,
            transport_type=TransportType.FLIGHT,
            price_total=money(total),
            price_per_person=money(total / Decimal(persons)),
            currency="PLN",
            offer_url=offer_url,
            hotel_code=str(raw_offer.get("hotelInc")),
            room_code=raw_offer.get("roomName") or None,
            hotel_lat=_coord(raw_offer.get("latitude") or raw_offer.get("hotelLatitude")),
            hotel_lon=_coord(raw_offer.get("longitude") or raw_offer.get("hotelLongitude")),
            hotel_features=anex_features(raw_offer) or None,
        )
