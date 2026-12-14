"""Grecos offer card -> NormalizedOffer.

Input is one element of the ``LoadMoreOffers`` JSON list (see provider.py). Field meanings,
checked in Dec 2026 against the cards and the hotel's own term list
(``/api/sitecore/Hotel/HotelAllOffersAsJson``):

- ``Merlin_FullPriceParsed`` ("5 834") is the price for the whole party,
  ``Merlin_AdultPrice`` the price of one adult.
- ``Merlin_ParsedStartFullDate`` ("So 6.11.2027") is the departure day and
  ``Merlin_Duration`` the number of nights (15.10 -> 22.10 is "7").
- ``Query_AdultsChildenQueryString`` repeats the party the price is for, with each child's
  birth date ("&Adults=3&Children=1&Child1=20190510&Child2=20140301": Grecos counts a
  child old enough for an adult bed as an adult, so we count people and use the birth
  dates for the children's ages).
- ``Hotel_OfferUrlWithOfferCode`` + ``Merlin_Id`` + the party query is the offer page.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs

from app.core.party import age_on
from app.hotels.features import grecos_features
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.providers.common import money, resolve_meal_type, to_decimal
from app.providers.grecos.provider import offer_country_slug
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

COUNTRY_NAMES = {"grecja": "Grecja", "cypr": "Cypr"}
_STARS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _amount(text: Any) -> Decimal | None:
    return to_decimal(re.sub(r"\s", "", str(text or "")).replace(",", "."))


def _coord(value: Any) -> float | None:
    number = to_decimal(str(value or "").replace(",", "."))
    return float(number) if number is not None and number != 0 else None


def _start_date(text: Any) -> date | None:
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", str(text or ""))
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _stars(css: Any) -> float | None:
    """ "four-stars stars-plus" -> 4.5"""
    text = str(css or "")
    m = re.match(r"(one|two|three|four|five)-stars", text)
    if not m:
        return None
    return _STARS[m.group(1)] + (0.5 if "stars-plus" in text else 0.0)


def party_from_query(query: str, departure: date) -> tuple[int, list[int]] | None:
    """(adults, children's ages) from "&Adults=3&Children=1&Child1=20190510&Child2=..."."""
    q = parse_qs(query.lstrip("&?"))
    try:
        people = int(q["Adults"][0]) + int(q.get("Children", ["0"])[0])
    except (KeyError, ValueError):
        return None
    births = []
    for key in sorted(k for k in q if re.fullmatch(r"Child\d+", k)):
        try:
            births.append(datetime.strptime(q[key][0], "%Y%m%d").date())
        except ValueError:
            return None
    ages = sorted(age_on(b, departure) for b in births)
    return people - len(ages), ages


class GrecosNormalizer(BaseNormalizer):
    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        hotel_name = raw_offer.get("Hotel_Name")
        code = raw_offer.get("Merlin_HotelCode")
        label = f"{code}:{raw_offer.get('Merlin_ParsedStartFullDate')}"
        if not hotel_name or not code:
            return self.reject(label, "missing hotel")

        departure_date = _start_date(raw_offer.get("Merlin_ParsedStartFullDate"))
        if departure_date is None:
            return self.reject(label, "missing departure date")
        try:
            nights = int(str(raw_offer.get("Merlin_Duration") or "").strip())
        except ValueError:
            return self.reject(label, "missing number of nights")
        if nights <= 0:
            return self.reject(label, "missing number of nights")

        party = party_from_query(
            str(raw_offer.get("Query_AdultsChildenQueryString") or ""), departure_date
        )
        if party is None or party[0] <= 0:
            return self.reject(label, "unknown number of travellers")
        adults, child_ages = party
        persons = adults + len(child_ages)

        total = _amount(raw_offer.get("Merlin_FullPriceParsed"))
        if total is None or total <= 0:
            return self.reject(label, "missing price")

        departure_city = (raw_offer.get("Merlin_FlightFrom") or "").strip()
        if not departure_city:
            return self.reject(label, "missing departure airport")

        slug = offer_country_slug(raw_offer)
        country = COUNTRY_NAMES.get(slug or "")
        if country is None:
            return self.reject(label, "missing country")
        region = str(raw_offer.get("Hotel_Location_Name") or "").strip()
        if region.lower().startswith(country.lower() + " - "):
            region = region[len(country) + 3 :]

        offer_id = raw_offer.get("Merlin_Id")
        path = raw_offer.get("Hotel_OfferUrlWithOfferCode")
        raw_url = (
            f"{path}{offer_id}{raw_offer.get('Query_AdultsChildenQueryString') or ''}"
            if path and offer_id
            else None
        )
        offer_url = build_direct_offer_url(Provider.GRECOS, label, raw_url)
        if not offer_url:
            return self.reject(label, "missing offer link")

        board = raw_offer.get("Merlin_BoardStandardDesc")
        meal_type = resolve_meal_type(board)
        external_id = ":".join(
            [
                "grecos",
                str(code),
                departure_date.isoformat(),
                f"{nights}n",
                departure_city.upper(),
                meal_type.value,
            ]
        )
        image = raw_offer.get("Hotel_ListingImageUrl")
        departure_time = str(raw_offer.get("Merlin_ParsedDepartureTime") or "")

        return NormalizedOffer(
            external_id=external_id,
            provider=Provider.GRECOS,
            title=hotel_name,
            country=country,
            region=region or None,
            city=raw_offer.get("Merlin_City") or None,
            hotel_name=hotel_name,
            hotel_stars=_stars(raw_offer.get("Hotel_Standard_Stars_Css")),
            hotel_rating=None,  # Hotel_AverageRating is "0" on every card
            departure_date=departure_date,
            return_date=departure_date + timedelta(days=nights),
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=len(child_ages),
            child_ages=child_ages or None,
            meal_type=meal_type,
            transport_type=TransportType.FLIGHT,  # the card names the departure airport
            price_total=money(total),
            price_per_person=money(total / Decimal(persons)),
            currency="PLN",
            offer_url=offer_url,
            image_url=f"https://www.grecos.pl{image}"
            if image and str(image).startswith("/")
            else image,
            hotel_code=str(code),
            outbound_time=departure_time if re.fullmatch(r"\d{2}:\d{2}", departure_time) else None,
            hotel_lat=_coord(raw_offer.get("Hotel_GPS_Latitude")),
            hotel_lon=_coord(raw_offer.get("Hotel_GPS_Longitude")),
            hotel_features=grecos_features(raw_offer) or None,
        )
