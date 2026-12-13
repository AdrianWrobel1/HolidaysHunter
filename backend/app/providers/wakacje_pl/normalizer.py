"""Wakacje.pl offer -> NormalizedOffer.

Input is one element of ``storeOffers.offers.data`` from the search page's ``__NEXT_DATA__``
(see ``parse_wakacje_html``), plus ``_search`` (travellers, price basis) and ``_href`` (the
card link). Wakacje.pl searches by default with ``totalPrice: true`` for 2 adults, and the card
says "4 139 zł za wszystkich": ``price`` is then the total for all travellers, not per person.
"""

import logging
import re
from datetime import date
from typing import Any

from app.core.countries import normalize_country_name
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.providers.common import (
    rating_to_10,
    resolve_meal_type,
    split_price,
    stars_or_none,
    to_decimal,
)
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

logger = logging.getLogger(__name__)

WAKACJE_RATING_SCALE = 10.0
IMAGE_HOST = "https://i.wakacje.pl"

_TRANSPORT = {
    "samolot": TransportType.FLIGHT,
    "autokar": TransportType.BUS,
    "dojazd własny": TransportType.SELF_TRANSPORT,
    "pociąg": TransportType.TRAIN,
    "rejs": TransportType.CRUISE,
}


def _iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _name(place: Any, key: str) -> str | None:
    node = place.get(key) if isinstance(place, dict) else None
    return node.get("name") if isinstance(node, dict) else None


class WakacjePlNormalizer(BaseNormalizer):
    """Maps a Wakacje.pl search-result offer to NormalizedOffer."""

    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        offer_id = raw_offer.get("id")
        if not offer_id:
            return self.reject(None, "missing offer id")

        departure_date = _iso_date(raw_offer.get("departureDate"))
        return_date = _iso_date(raw_offer.get("returnDate"))
        if departure_date is None or return_date is None:
            return self.reject(offer_id, "missing departure or return date")
        nights = raw_offer.get("durationNights") or raw_offer.get("duration")
        if not isinstance(nights, int) or nights <= 0:
            return self.reject(offer_id, "missing number of nights")

        search = raw_offer.get("_search") or {}
        adults = search.get("adults")
        children = search.get("children") or 0
        if not isinstance(adults, int) or adults <= 0 or "total_price" not in search:
            return self.reject(offer_id, "search set-up (travellers / price basis) unknown")

        amount = to_decimal(raw_offer.get("price"))
        if amount is None or amount <= 0:
            return self.reject(offer_id, "missing price")
        currency = raw_offer.get("shownCurrency") or "PLN"
        if currency != "PLN":
            return self.reject(offer_id, f"unsupported currency {currency}")
        price_total, price_per_person = split_price(
            amount, adults + children, amount_is_per_person=not search["total_price"]
        )

        departure_city = raw_offer.get("departurePlace")
        if not departure_city:
            return self.reject(offer_id, "missing departure place")
        transport = _TRANSPORT.get(
            str(raw_offer.get("departureTypeName") or "").strip().lower(), TransportType.UNKNOWN
        )

        place = raw_offer.get("place") or {}
        raw_country = _name(place, "country")
        if not raw_country:
            return self.reject(offer_id, "missing country")
        country = normalize_country_name(raw_country)
        region = _name(place, "region")
        if region and region.lower() == country.lower():
            region = None

        offer_url = build_direct_offer_url(Provider.WAKACJE_PL, str(offer_id), raw_offer.get("_href"))
        if not offer_url:
            return self.reject(offer_id, "missing offer link")

        meal_desc = raw_offer.get("serviceDesc")
        meal_type = resolve_meal_type(meal_desc)

        # Wakacje.pl lists offers of many tour operators; one hotel can appear for several
        # dates, airports and boards, so the hotel id alone is not an offer identity.
        external_id = ":".join(
            [
                "wak",
                str(offer_id),
                departure_date.isoformat(),
                f"{nights}n",
                str(raw_offer.get("departurePlaceCode") or departure_city).upper(),
                re.sub(r"\s+", "-", str(meal_desc or meal_type.value).strip().lower()),
                str(raw_offer.get("tourOpCode") or raw_offer.get("tourOperator") or ""),
            ]
        )

        photos = raw_offer.get("photos")
        first_photo = None
        if isinstance(photos, dict):
            first_photo = next((v[0] for v in photos.values() if isinstance(v, list) and v), None)
        elif isinstance(photos, list) and photos:
            first_photo = photos[0]
        image_url = (
            first_photo if not first_photo or first_photo.startswith("http") else IMAGE_HOST + first_photo
        )

        hotel_name = raw_offer.get("name")
        if not hotel_name:
            return self.reject(offer_id, "missing hotel name")

        return NormalizedOffer(
            external_id=external_id,
            hotel_code=str(raw_offer.get("hotelId") or offer_id),
            room_code=str(raw_offer["roomCode"]) if raw_offer.get("roomCode") else None,
            provider=Provider.WAKACJE_PL,
            title=hotel_name,
            country=country,
            region=region,
            city=_name(place, "city"),
            hotel_name=hotel_name,
            hotel_stars=stars_or_none(raw_offer.get("category")),
            hotel_rating=rating_to_10(raw_offer.get("ratingValue"), WAKACJE_RATING_SCALE),
            # The page shows "ratingRecommends" as "<n> opinii" next to the score.
            review_count=_int_or_none(raw_offer.get("ratingRecommends")),
            review_source=(
                "wakacje_pl"
                if rating_to_10(raw_offer.get("ratingValue"), WAKACJE_RATING_SCALE) is not None
                else None
            ),
            departure_date=departure_date,
            return_date=return_date,
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=children,
            meal_type=meal_type,
            transport_type=transport,
            price_total=price_total,
            price_per_person=price_per_person,
            currency="PLN",
            offer_url=offer_url,
            image_url=image_url,
        )


def _int_or_none(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)
