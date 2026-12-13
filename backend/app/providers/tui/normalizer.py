import logging
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.countries import normalize_country_name
from app.core.party import age_on
from app.hotels.features import tui_features
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.providers.common import rating_to_10, resolve_meal_type, stars_or_none
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

logger = logging.getLogger(__name__)

def _parse_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _flight_time(flight: Any) -> str | None:
    """Local departure time "HH:MM" of a TUI flight block, None when absent."""
    if not isinstance(flight, dict):
        return None
    dep = flight.get("departure") if isinstance(flight.get("departure"), dict) else {}
    raw = str(dep.get("time") or "").strip()
    m = _TIME_RE.match(raw)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    val_str = str(value).strip()
    # Check for DD.MM.YYYY
    if "." in val_str and len(val_str) >= 10:
        parts = val_str[:10].split(".")
        if len(parts) == 3:
            try:
                return date(int(parts[2]), int(parts[1]), int(parts[0]))
            except ValueError:
                pass
    try:
        return date.fromisoformat(val_str[:10])
    except (ValueError, TypeError):
        return None


TUI_RATING_SCALE = 5.0  # TripAdvisor bubbles
# Children in TUI's offer code: "...Ch02BD2018051020210302..." = 2 children born
# 2018-05-10 and 2021-03-02 (checked live Dec 2026).
_CHILDREN_CODE_RE = re.compile(r"Ch(\d{2})BD((?:\d{8})+)")


def child_ages_from_offer_code(code: str, children: int, departure: date) -> list[int] | None:
    """Children's ages on the departure day as TUI priced them; None when not in the code."""
    m = _CHILDREN_CODE_RE.search(code or "")
    if not m or int(m.group(1)) != children:
        return None
    raw = m.group(2)
    births: list[date] = []
    for i in range(0, len(raw), 8):
        chunk = raw[i : i + 8]
        try:
            births.append(date(int(chunk[:4]), int(chunk[4:6]), int(chunk[6:8])))
        except ValueError:
            return None
    if len(births) != children:
        return None
    return sorted(age_on(b, departure) for b in births)


_PARTICIPANTS_RE = re.compile(r"(\d+)\s*Doros\S*\s*(?:\+\s*(\d+)\s*Dzie)?", re.IGNORECASE)


class TuiNormalizer(BaseNormalizer):
    """Maps TUI raw __NEXT_DATA__ JSON offer to NormalizedOffer schema."""

    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        offer_id = raw_offer.get("offerCode")
        if not offer_id:
            # hotelCode alone is not an offer: one hotel has many dates/airports/boards
            return self.reject(raw_offer.get("hotelCode"), "missing offerCode")

        participants = _PARTICIPANTS_RE.search(str(raw_offer.get("participants") or ""))
        adults = raw_offer.get("adultCount") or (int(participants.group(1)) if participants else None)
        children = raw_offer.get("childCount") or (
            int(participants.group(2)) if participants and participants.group(2) else 0
        )
        if not adults:
            return self.reject(offer_id, "unknown number of travellers")

        price_per_person = _parse_decimal(
            raw_offer.get("discountPerPersonPrice") or raw_offer.get("originalPerPersonPrice")
        )
        price_total = _parse_decimal(
            raw_offer.get("discountFullPrice") or raw_offer.get("originalFullPrice")
        )
        if children and price_total:
            # TUI's "per person" is the adult price; for a family use the average, the same
            # basis as ITAKA and Rainbow, so family prices compare across providers.
            price_per_person = (price_total / (adults + children)).quantize(Decimal("0.01"))
        if price_per_person is None and price_total is not None:
            price_per_person = (price_total / (adults + children)).quantize(Decimal("0.01"))
        elif price_total is None and price_per_person is not None:
            price_total = price_per_person * (adults + children)
        if not price_per_person or not price_total or price_total <= 0 or price_per_person <= 0:
            return self.reject(offer_id, "missing price")
        if (raw_offer.get("currency") or "PLN") != "PLN":
            return self.reject(offer_id, f"unsupported currency {raw_offer.get('currency')}")

        departure_date = _parse_date(raw_offer.get("departureDate"))
        if departure_date is None:
            return self.reject(offer_id, "missing departure date")
        nights_raw = raw_offer.get("durationNights") or raw_offer.get("duration")
        try:
            nights = int(nights_raw)
        except (TypeError, ValueError):
            return self.reject(offer_id, "missing number of nights")
        return_date = _parse_date(raw_offer.get("returnDate")) or departure_date + timedelta(days=nights)

        departure_city = raw_offer.get("departureAirport")
        if not departure_city:
            return self.reject(offer_id, "missing departure airport")

        hotel_name = (raw_offer.get("hotelName") or "").strip()
        if not hotel_name:
            return self.reject(offer_id, "missing hotel name")

        breadcrumbs = [b for b in raw_offer.get("breadcrumbs") or [] if isinstance(b, dict)]
        raw_country = breadcrumbs[0].get("label") if breadcrumbs else raw_offer.get("countryName")
        if not raw_country:
            return self.reject(offer_id, "missing country")
        country = normalize_country_name(raw_country)
        raw_region = breadcrumbs[1].get("label") if len(breadcrumbs) > 1 else raw_offer.get("regionName")
        region = raw_region if raw_region and raw_region.lower() != country.lower() else None

        offer_url = build_direct_offer_url(Provider.TUI, str(offer_id), raw_offer.get("offerUrl"))
        if not offer_url:
            return self.reject(offer_id, "missing offer link")

        gallery = raw_offer.get("gallery") or []
        image_url = raw_offer.get("imageUrl") or (
            gallery[0].get("url") if gallery and isinstance(gallery[0], dict) else None
        )

        return NormalizedOffer(
            external_id=str(offer_id),
            hotel_code=str(raw_offer["hotelCode"]) if raw_offer.get("hotelCode") else None,
            provider=Provider.TUI,
            title=hotel_name,
            country=country,
            region=region,
            city=raw_offer.get("city") or raw_offer.get("cityName"),
            hotel_name=hotel_name,
            hotel_stars=stars_or_none(raw_offer.get("hotelStandard")),
            hotel_rating=rating_to_10(raw_offer.get("tripAdvisorRating"), TUI_RATING_SCALE),
            review_count=(
                int(raw_offer["tripAdvisorReviewsNo"])
                if isinstance(raw_offer.get("tripAdvisorReviewsNo"), int)
                and not isinstance(raw_offer.get("tripAdvisorReviewsNo"), bool)
                else None
            ),
            review_source=(
                "tripadvisor" if raw_offer.get("tripAdvisorRating") is not None else None
            ),
            departure_date=departure_date,
            return_date=return_date,
            duration_nights=nights,
            departure_city=departure_city,
            adults=adults,
            children=children,
            child_ages=(
                child_ages_from_offer_code(str(offer_id), children, departure_date) if children else None
            ),
            meal_type=resolve_meal_type(raw_offer.get("boardType") or raw_offer.get("boardName")),
            transport_type=TransportType.FLIGHT,
            price_total=price_total,
            price_per_person=price_per_person,
            currency="PLN",
            offer_url=offer_url,
            image_url=image_url,
            outbound_time=_flight_time(raw_offer.get("departureFlight")),
            return_time=_flight_time(raw_offer.get("returnFlight")),
            hotel_lat=_coord(raw_offer.get("latitude"), 90, raw_offer.get("longitude")),
            hotel_lon=_coord(raw_offer.get("longitude"), 180, raw_offer.get("latitude")),
            hotel_features=tui_features(raw_offer),
            arrival_airport=_arrival_airport(raw_offer.get("departureFlight")),
        )


def _coord(value: Any, limit: float, other: Any) -> float | None:
    """A coordinate only when both lat and lon are real numbers (0,0 = missing)."""
    ok = [
        isinstance(v, int | float) and not isinstance(v, bool) and v != 0 for v in (value, other)
    ]
    if not all(ok) or not -limit <= value <= limit:
        return None
    return float(value)


def _arrival_airport(flight: Any) -> str | None:
    if not isinstance(flight, dict):
        return None
    code = str((flight.get("arrival") or {}).get("airportCode") or "").strip().upper()
    return code if len(code) == 3 and code.isalpha() else None
