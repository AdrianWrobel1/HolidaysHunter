"""Rainbow (r.pl) offer block -> NormalizedOffer.

Input is one element of ``$sszukajBloczki`` from the search page's Nuxt state (see
``parse_rainbow_html``). Field meanings, checked against the rendered cards:

- ``Cena.Cena`` is per person when ``Cena.CzyCenaZaOsobe`` is true (card shows "zł/os.").
- ``TerminWyjazdu`` is the departure of the priced variant; ``BazoweInformacje.LiczbaNocy`` and
  ``LiczbaDni`` give nights and days ("9 dni / 7 noclegów").
- ``Przystanki`` lists departure airports; the priced one is the stop whose id is encoded in
  ``UnikalnyKluczOferty`` (the card shows it first, "Katowice (+1)").
- ``Wyzywienia`` lists boards; the priced one is shown first ("Bez wyżywienia (+1)").
- ``BazoweInformacje.DatyUrodzenia`` are the travellers the price was computed for.
"""

import base64
import binascii
import logging
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.countries import normalize_country_name
from app.core.party import ADULT_AGE, age_on
from app.models.enums import Provider, TransportType
from app.providers.base import BaseNormalizer
from app.hotels.features import rainbow_features
from app.providers.common import (
    rating_to_10,
    resolve_meal_type,
    split_price,
    stars_or_none,
    to_decimal,
)
from app.providers.schemas import NormalizedOffer, build_direct_offer_url

logger = logging.getLogger(__name__)

_WARSAW = ZoneInfo("Europe/Warsaw")
RAINBOW_RATING_SCALE = 6.0  # r.pl shows customer ratings as "x/6"


def _local_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(_WARSAW)
    return moment.date()


def _count_travellers(birth_dates: list[Any], departure: date) -> tuple[int, list[int]]:
    """Adults and the children's ages on the departure day."""
    adults = 0
    child_ages: list[int] = []
    for raw in birth_dates:
        try:
            born = date.fromisoformat(str(raw)[:10])
        except ValueError:
            continue
        age = age_on(born, departure)
        if age >= ADULT_AGE:
            adults += 1
        else:
            child_ages.append(age)
    return adults, sorted(child_ages)


def _priced_stop(block: dict[str, Any]) -> dict[str, Any] | None:
    stops = [s for s in block.get("Przystanki") or [] if isinstance(s, dict)]
    if not stops:
        return None
    try:
        key = base64.b64decode(block.get("UnikalnyKluczOferty") or "", validate=False)
    except (binascii.Error, ValueError):
        key = b""
    for stop in stops:
        stop_id = stop.get("PrzystanekId")
        if (
            isinstance(stop_id, int)
            and 0 < stop_id < 1 << 24
            and stop_id.to_bytes(3, "little") in key
        ):
            return stop
    return stops[0]


class RainbowNormalizer(BaseNormalizer):
    """Maps a Rainbow Nuxt offer block to NormalizedOffer."""

    def normalize(self, raw_offer: dict[str, Any]) -> NormalizedOffer | None:
        base = raw_offer.get("BazoweInformacje")
        if not isinstance(base, dict):
            return self.reject(raw_offer.get("Klucz"), "not a Rainbow offer block")

        hotel_name = base.get("NazwaHoteluWWW") or base.get("OfertaNazwa")
        label = raw_offer.get("Klucz") or hotel_name

        departure_date = _local_date(raw_offer.get("TerminWyjazdu"))
        if departure_date is None:
            return self.reject(label, "missing departure date")

        nights = base.get("LiczbaNocy")
        days = base.get("LiczbaDni")
        if not isinstance(nights, int) or nights <= 0:
            return self.reject(label, "missing number of nights")
        return_date = (
            departure_date + timedelta(days=days - 1)
            if isinstance(days, int) and days > 0
            else departure_date + timedelta(days=nights)
        )

        adults, child_ages = _count_travellers(base.get("DatyUrodzenia") or [], departure_date)
        children = len(child_ages)
        if adults <= 0:
            return self.reject(label, "unknown number of travellers")

        price_info = raw_offer.get("Cena") or {}
        amount = to_decimal(price_info.get("Cena"))
        if amount is None or amount <= 0:
            return self.reject(label, "missing price")
        per_person_flag = price_info.get("CzyCenaZaOsobe")
        if per_person_flag is None:
            return self.reject(label, "price basis (per person / total) unknown")
        price_total, price_per_person = split_price(
            amount, adults + children, amount_is_per_person=bool(per_person_flag)
        )

        stop = _priced_stop(raw_offer)
        departure_city = stop.get("Nazwa") if stop else None
        if not departure_city:
            return self.reject(label, "missing departure airport")
        transport = TransportType.FLIGHT if stop.get("CzySamolot") else TransportType.UNKNOWN

        meals = [m for m in raw_offer.get("Wyzywienia") or [] if isinstance(m, dict)]
        meal_name = meals[0].get("Nazwa") if meals else None
        meal_type = resolve_meal_type(meal_name)

        countries = base.get("Panstwa") or []
        if not countries:
            return self.reject(label, "missing country")
        country = normalize_country_name(countries[0])
        regions = [r for r in base.get("Regiony") or [] if r]
        region = regions[0] if regions and regions[0].lower() != country.lower() else None

        offer_url = build_direct_offer_url(Provider.RAINBOW, str(label), base.get("OfertaUrl"))
        if not offer_url:
            return self.reject(label, "missing offer link")

        airport_code = (stop.get("Iata") or stop.get("MiastoUrl") or departure_city).upper()
        meal_key = (meals[0].get("Url") if meals else None) or meal_type.value
        external_id = ":".join(
            [
                "rpl",
                str(base.get("KluczProduktHotel") or base.get("ProduktId") or hotel_name),
                departure_date.isoformat(),
                f"{nights}n",
                airport_code,
                meal_key,
            ]
        )

        rating = raw_offer.get("Ocena") or {}
        hotel_rating = (
            rating_to_10(rating.get("Ocena"), RAINBOW_RATING_SCALE)
            if rating.get("CzyPokazywac")
            else None
        )
        photos = raw_offer.get("Zdjecia") or []

        return NormalizedOffer(
            hotel_features=rainbow_features(raw_offer),
            external_id=external_id,
            hotel_code=str(base.get("KluczProduktHotel") or base.get("ProduktId") or "") or None,
            provider=Provider.RAINBOW,
            title=base.get("OfertaNazwa") or hotel_name,
            country=country,
            region=region,
            city=None,
            hotel_name=hotel_name,
            hotel_stars=stars_or_none(base.get("GwiazdkiHotelu")),
            hotel_rating=hotel_rating,
            review_count=(
                int(rating["IloscOcen"])
                if hotel_rating is not None and isinstance(rating.get("IloscOcen"), int | float)
                else None
            ),
            review_source="rainbow" if hotel_rating is not None else None,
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
            image_url=photos[0] if photos else None,
        )
