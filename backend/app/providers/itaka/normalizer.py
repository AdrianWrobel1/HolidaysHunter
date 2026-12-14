"""ITAKA offer -> NormalizedOffer.

Input is one element of the offer list from the search page's ``__NEXT_DATA__`` React Query
state (see ``parse_itaka_html``). Checked against the rendered cards:

- ``price`` and ``participants[].price`` are in grosze (599800 -> 5 998 zł total, card shows
  "2 999 zł /os." = ``participants[0].price``).
- ``duration.days`` counts days ("6.08 - 13.08.2026 (8 dni)"); nights are hotel ``endDate`` minus
  ``beginDate``.
- the hotel segment's ``meal.title`` is the board ("All inclusive ultra 24h", "2 posiłki",
  "Śniadania").
- ``content.hotelRating`` is the star category x10 (45 -> 4.5*); customer rating is
  ``content.reviews.customersRating`` on ITAKA's 6-point scale.
- the page links offers as ``/wczasy/<country>/<province>/<hotel-slug>,<supplierObjectId>/?id=``
  (round trips: ``/wycieczki/...``) with the offer id URL-encoded twice.
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from app.core.countries import normalize_country_name
from app.core.party import age_on
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.hotels.features import itaka_features
from app.providers.common import money, rating_to_10, resolve_meal_type, slugify, stars_or_none
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

logger = logging.getLogger(__name__)

ITAKA_RATING_SCALE = 6.0
_GROSZE = Decimal(100)

_TRANSPORT = {
    "flight": TransportType.FLIGHT,
    "bus": TransportType.BUS,
    "coach": TransportType.BUS,
    "train": TransportType.TRAIN,
    "cruise": TransportType.CRUISE,
}


def _iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _coord(value: Any, limit: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if -limit <= value <= limit and value != 0 else None


def _grosze_to_pln(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return money(Decimal(str(value)) / _GROSZE)


def build_itaka_offer_path(offer: dict[str, Any], content: dict[str, Any]) -> str | None:
    """Offer path in the same shape the ITAKA search page renders for its own links."""
    groups = offer.get("participantGroups") or [{}]
    offer_id = offer.get("id") or (groups[0] if isinstance(groups[0], dict) else {}).get("rateId")
    supplier_code = offer.get("supplierObjectId")
    hotel_title = content.get("title")
    geo = [g for g in content.get("geographicalIdentifiers") or [] if isinstance(g, dict)]
    country = next((g.get("id") for g in geo if g.get("type") == "country"), None)
    if not (offer_id and supplier_code and hotel_title and country):
        return None
    province = next((g.get("id") for g in geo if g.get("type") in ("province", "region")), None)
    parts = [country, province] if province else [country]
    encoded_id = quote(quote(str(offer_id), safe=""), safe="")
    section = "wycieczki" if offer.get("rateType") == "roundTrip" else "wczasy"
    return f"/{section}/{'/'.join(parts)}/{slugify(hotel_title)},{supplier_code}/?id={encoded_id}"


class ItakaNormalizer(BaseNormalizer):
    """Maps an ITAKA search-result offer to NormalizedOffer."""

    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        # Two shapes seen on itaka.pl: rate fields on the offer itself (search page, Aug 2026)
        # or inside participantGroups[0] (older listing page, kept in tests/fixtures).
        groups = raw_offer.get("participantGroups") or []
        group = groups[0] if groups and isinstance(groups[0], dict) else {}
        offer_id = raw_offer.get("id") or group.get("rateId")
        if not offer_id:
            return self.reject(raw_offer.get("supplierObjectId"), "missing offer id")
        label = raw_offer.get("supplierObjectId") or str(offer_id)[:24]

        if (raw_offer.get("currency") or "PLN") != "PLN":
            return self.reject(label, f"unsupported currency {raw_offer.get('currency')}")
        price_total = _grosze_to_pln(raw_offer.get("price") or group.get("price"))
        if price_total is None:
            return self.reject(label, "missing price")

        participants = [
            p
            for p in raw_offer.get("participants") or group.get("participants") or []
            if isinstance(p, dict)
        ]
        adults = sum(1 for p in participants if p.get("type") == "adult")
        children = sum(1 for p in participants if p.get("type") in ("child", "infant"))
        if adults <= 0:
            return self.reject(label, "unknown number of travellers")
        first_adult = next(p for p in participants if p.get("type") == "adult")
        if children:
            # Children pay less than adults: for a family, "per person" is the average,
            # the same basis Rainbow uses, so family prices compare across providers.
            price_per_person = money(price_total / (adults + children))
        else:
            price_per_person = _grosze_to_pln(first_adult.get("price")) or money(
                price_total / adults
            )

        segments = [s for s in raw_offer.get("segments") or [] if isinstance(s, dict)]
        stay = next((s for s in segments if s.get("type") == "hotel"), None) or next(
            (s for s in segments if s.get("type") in ("trip", "circuit", "tour")), None
        )
        if stay is None:
            return self.reject(label, "no hotel/trip segment")
        departure_date = _iso_date(stay.get("beginDate"))
        return_date = _iso_date(stay.get("endDate"))
        if departure_date is None or return_date is None or return_date <= departure_date:
            return self.reject(label, "missing stay dates")
        nights = (return_date - departure_date).days

        outbound = next((s for s in segments if s.get("type") in _TRANSPORT), None)
        departure_city = ((outbound or {}).get("departure") or {}).get("title")
        if not departure_city:
            return self.reject(label, "no transport in offer (hotel only, not a package)")
        transport = _TRANSPORT[outbound["type"]]

        content = stay.get("content") if isinstance(stay.get("content"), dict) else {}
        hotel_name = content.get("title")
        if not hotel_name:
            return self.reject(label, "missing hotel name")

        geo = [g for g in content.get("geographicalIdentifiers") or [] if isinstance(g, dict)]
        raw_country = next((g.get("title") for g in geo if g.get("type") == "country"), None)
        if not raw_country:
            return self.reject(label, "missing country")
        country = normalize_country_name(raw_country)
        region = next((g.get("title") for g in geo if g.get("type") in ("province", "region")), None)
        if region and region.lower() == country.lower():
            region = None
        if region is None and raw_country.lower() != country.lower():
            region = raw_country  # e.g. "Madera" -> country Portugalia, region Madera

        stay_groups = stay.get("participantGroups") or [{}]
        meal = stay.get("meal") or (stay_groups[0] if isinstance(stay_groups[0], dict) else {}).get("meal")
        meal_type = resolve_meal_type((meal or {}).get("title"))
        room = stay.get("room") or (stay_groups[0] if isinstance(stay_groups[0], dict) else {}).get("room")
        room_code = (room or {}).get("id") if isinstance(room, dict) else None

        offer_url = build_direct_offer_url(
            Provider.ITAKA, label, build_itaka_offer_path(raw_offer, content)
        )
        if not offer_url:
            return self.reject(label, "cannot build offer link")
        if raw_offer.get("_party_query"):
            # without the participants the agency's page shows the 2-adult price
            offer_url = f"{offer_url}&{raw_offer['_party_query']}"
        child_ages = _child_ages(participants, departure_date)

        stars_raw = content.get("hotelRating")
        hotel_stars = stars_or_none(stars_raw / 10) if isinstance(stars_raw, int | float) else None
        reviews = content.get("reviews") if isinstance(content.get("reviews"), dict) else {}
        hotel_rating = rating_to_10(reviews.get("customersRating"), ITAKA_RATING_SCALE)
        review_count, review_details = _itaka_reviews(reviews)

        photos = content.get("photos") if isinstance(content.get("photos"), dict) else {}
        gallery = photos.get("gallery") or []

        geoloc = content.get("geolocation") if isinstance(content.get("geolocation"), dict) else {}
        hotel_lat, hotel_lon = _coord(geoloc.get("lat"), 90), _coord(geoloc.get("lng"), 180)

        return NormalizedOffer(
            hotel_lat=hotel_lat if hotel_lon is not None else None,
            hotel_lon=hotel_lon if hotel_lat is not None else None,
            hotel_features=itaka_features(content),
            external_id=str(offer_id),
            hotel_code=str(raw_offer["supplierObjectId"]) if raw_offer.get("supplierObjectId") else None,
            room_code=str(room_code) if room_code else None,
            provider=Provider.ITAKA,
            title=hotel_name,
            country=country,
            region=region,
            city=None,
            hotel_name=hotel_name,
            hotel_stars=hotel_stars,
            hotel_rating=hotel_rating,
            departure_date=departure_date,
            return_date=return_date,
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=children,
            child_ages=child_ages,
            meal_type=meal_type,
            transport_type=transport,
            price_total=price_total,
            price_per_person=price_per_person,
            currency="PLN",
            offer_url=offer_url,
            image_url=gallery[0] if gallery else None,
            review_count=review_count,
            review_source="itaka" if hotel_rating is not None or review_count else None,
            review_details=review_details,
        )


def _child_ages(participants: list[dict], departure: date) -> list[int] | None:
    """Children's ages on the departure day, from the birth dates ITAKA priced them for."""
    ages: list[int] = []
    for p in participants:
        if p.get("type") not in ("child", "infant"):
            continue
        born = _iso_date(p.get("birthDate"))
        if born is None:
            return None  # a child without a birth date: ages unknown
        ages.append(age_on(born, departure))
    return sorted(ages) or None


def _itaka_reviews(reviews: dict) -> tuple[int | None, dict | None]:
    """Review count and per-category scores (converted from ITAKA's 6-point scale to 0-10)."""
    count = reviews.get("reviewsNumber")
    count = int(count) if isinstance(count, int | float) and not isinstance(count, bool) else None
    categories: dict[str, float] = {}
    for item in reviews.get("ratings") or []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        score = rating_to_10(item.get("value"), ITAKA_RATING_SCALE)
        if score is not None:
            categories[str(item["title"])] = score
    positive = reviews.get("positiveReviewsPercentage")
    details: dict = {}
    if categories:
        details["categories"] = categories
    if isinstance(positive, int | float) and not isinstance(positive, bool) and 0 <= positive <= 100:
        details["positive_pct"] = positive
    return count, details or None
