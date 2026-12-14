"""Exim Tours search result -> NormalizedOffer.

Input is one element of ``tours`` from ``/api/searchapi/getsearchresult`` (see provider.py).
Field meanings, checked against the results page in Dec 2026:

- ``tour.price.total`` is the price for the whole party in PLN (the card's "Cena za
  wszystkich"); ``tour.rooms[].adults[].price`` and ``children[].price`` are per traveller
  and add up to it. ``children[].age`` are the ages the price was computed for.
- ``tour.date.from``/``to`` are the departure and return days; ``nightsCount`` the nights.
- ``tour.flight.departure.segments[0]`` is the outbound flight (``airport.from`` is the
  Polish departure airport), ``tour.flight.arrival.segments[0]`` the flight back.
- ``hotel.trustYou`` is the TrustYou score on a 0-5 scale with its review count.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.countries import normalize_country_name
from app.hotels.features import exim_features
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.providers.common import money, rating_to_10, resolve_meal_type, stars_or_none, to_decimal
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

logger = logging.getLogger(__name__)


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _clock(value: Any) -> str | None:
    text = str(value or "")
    return text[11:16] if len(text) >= 16 and text[13] == ":" else None


def _coord(value: Any) -> float | None:
    number = to_decimal(value)
    return float(number) if number is not None and number != 0 else None


def _first_segment(leg: Any) -> dict[str, Any]:
    segments = (leg or {}).get("segments") or [] if isinstance(leg, dict) else []
    return segments[0] if segments and isinstance(segments[0], dict) else {}


class EximNormalizer(BaseNormalizer):
    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        hotel = raw_offer.get("hotel")
        tour = raw_offer.get("tour")
        if not isinstance(hotel, dict) or not isinstance(tour, dict):
            return self.reject(raw_offer.get("detailUrl"), "not an Exim search result")
        hotel_name = hotel.get("name")
        label = f"{hotel.get('id')}:{(tour.get('date') or {}).get('from')}"
        if not hotel_name:
            return self.reject(label, "missing hotel name")

        departure_date = _day((tour.get("date") or {}).get("from"))
        return_date = _day((tour.get("date") or {}).get("to"))
        if departure_date is None or return_date is None:
            return self.reject(label, "missing travel dates")
        nights = tour.get("nightsCount")
        if not isinstance(nights, int) or nights <= 0:
            return self.reject(label, "missing number of nights")

        rooms = [r for r in tour.get("rooms") or [] if isinstance(r, dict)]
        if not rooms:
            return self.reject(label, "missing room")
        adults = sum(len(r.get("adults") or []) for r in rooms)
        child_ages = sorted(
            int(c["age"])
            for r in rooms
            for c in r.get("children") or []
            if isinstance(c.get("age"), int | float)
        )
        children = sum(len(r.get("children") or []) for r in rooms)
        if adults <= 0:
            return self.reject(label, "unknown number of travellers")
        if len(child_ages) != children:
            return self.reject(label, "children's ages missing")

        price = tour.get("price") or {}
        if price.get("currencyCode") not in (None, "PLN"):
            return self.reject(label, f"price in {price.get('currencyCode')}")
        total = to_decimal(price.get("total"))
        if total is None or total <= 0:
            return self.reject(label, "missing price")
        persons = adults + children
        price_total = money(total)
        price_per_person = money(total / Decimal(persons))

        outbound = _first_segment((tour.get("flight") or {}).get("departure"))
        inbound = _first_segment((tour.get("flight") or {}).get("arrival"))
        departure_city = (outbound.get("airport") or {}).get("from")
        if not departure_city:
            return self.reject(label, "missing departure airport")
        transport = (
            TransportType.FLIGHT if tour.get("transportType") == 1 else TransportType.UNKNOWN
        )

        crumbs = hotel.get("breadcrumbs") or {}
        if not crumbs.get("country"):
            return self.reject(label, "missing country")
        country = normalize_country_name(crumbs.get("country"))

        offer_url = build_direct_offer_url(Provider.EXIM, label, raw_offer.get("detailUrl"))
        if not offer_url:
            return self.reject(label, "missing offer link")

        room = rooms[0]
        meal_type = resolve_meal_type(room.get("meal"))
        airport = (outbound.get("airport") or {}).get("fromIATA") or departure_city
        external_id = ":".join(
            [
                "exim",
                str(hotel.get("id")),
                departure_date.isoformat(),
                f"{nights}n",
                str(airport).upper(),
                str(room.get("mealId") or meal_type.value),
            ]
        )

        trust = hotel.get("trustYou") or {}
        rating = rating_to_10(trust.get("score"), 5.0)
        reviews = trust.get("reviewsCount")
        images = [i for i in hotel.get("images") or [] if isinstance(i, dict)]
        image_url = (
            (images[0].get("previewImagePath") or images[0].get("smallImagePath"))
            if images
            else None
        )

        return NormalizedOffer(
            external_id=external_id,
            provider=Provider.EXIM,
            title=hotel_name,
            country=country,
            region=crumbs.get("destination") or None,
            city=crumbs.get("area") or None,
            hotel_name=hotel_name,
            hotel_stars=stars_or_none(hotel.get("starsCount")),
            hotel_rating=rating,
            review_count=int(reviews)
            if rating is not None and isinstance(reviews, int | float)
            else None,
            review_source="trustyou" if rating is not None else None,
            departure_date=departure_date,
            return_date=return_date,
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=children,
            child_ages=child_ages or None,
            meal_type=meal_type,
            transport_type=transport,
            price_total=price_total,
            price_per_person=price_per_person,
            currency="PLN",
            offer_url=offer_url,
            image_url=image_url,
            hotel_code=str(hotel.get("giata") or hotel.get("id") or "") or None,
            room_code=room.get("name") or None,
            outbound_time=_clock(outbound.get("date", {}).get("from")),
            return_time=_clock(inbound.get("date", {}).get("from")),
            hotel_lat=_coord((hotel.get("gps") or {}).get("latitude")),
            hotel_lon=_coord((hotel.get("gps") or {}).get("longitude")),
            hotel_features=exim_features(hotel) or None,
            arrival_airport=(outbound.get("airport") or {}).get("toIATA") or None,
        )
