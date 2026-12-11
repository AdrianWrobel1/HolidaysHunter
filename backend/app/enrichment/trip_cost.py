"""Real trip cost: the package price plus what you pay on top of it.

Two kinds of items:
- rules with a public source (Egypt visa fee, Greek climate resilience fee), and
- your own assumptions (getting to the airport, parking, extra baggage, tips), all editable via
  /api/trip-cost/settings. Every item in the breakdown says which kind it is.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.locations import SINAI_REGIONS, fold
from app.models.enrichment import AppSetting

SETTINGS_KEY = "trip_cost_settings"

# Egypt tourist visa on arrival, USD per person (30 USD since 1 March 2023). Sharm el-Sheikh
# arrivals staying on the Sinai coast up to 14 days get a free "Sinai only" stamp.
EGYPT_VISA_USD = 30.0
SINAI_FREE_DAYS = 14

# Greek climate resilience fee, EUR per room per night, by hotel stars (rates from 2025):
# high season 1 Apr - 31 Oct, low season 1 Nov - 31 Mar.
GREECE_FEE_EUR = {
    "high": {2: 2.0, 3: 5.0, 4: 10.0, 5: 15.0},
    "low": {2: 0.5, 3: 1.5, 4: 3.0, 5: 4.0},
}


class AirportCost(BaseModel):
    transport_round_trip_pln: float = Field(0, ge=0, description="Dojazd na lotnisko i z powrotem (cała grupa)")
    parking_per_day_pln: float = Field(0, ge=0, description="Parking przy lotnisku za dobę; 0 = bez parkingu")


class TripCostSettings(BaseModel):
    # Keys are departure airports exactly as offers show them (e.g. "Katowice", "Warszawa-Okęcie").
    airports: dict[str, AirportCost] = Field(default_factory=dict)
    default_airport: AirportCost | None = Field(
        None, description="Koszt dla lotnisk spoza listy; puste = nie doliczaj i pokaż ostrzeżenie"
    )
    checked_bag_per_person_pln: float = Field(
        0, ge=0, description="Dopłata za bagaż rejestrowany; w pakietach zwykle jest w cenie"
    )
    tips_per_person_per_day_pln: dict[str, float] = Field(
        default_factory=lambda: {"Egipt": 20.0, "Turcja": 15.0, "Tunezja": 15.0}
    )
    default_tips_per_person_per_day_pln: float = Field(10.0, ge=0)
    extra_per_person_pln: float = Field(0, ge=0, description="Np. dodatkowe ubezpieczenie")
    include_visa: bool = True
    include_local_taxes: bool = True
    eur_pln_fallback: float = Field(4.25, gt=0)
    usd_pln_fallback: float = Field(3.70, gt=0)


async def load_settings(session: AsyncSession) -> TripCostSettings:
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    ).scalar_one_or_none()
    return TripCostSettings.model_validate(row.value) if row else TripCostSettings()


async def save_settings(session: AsyncSession, settings: TripCostSettings) -> TripCostSettings:
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == SETTINGS_KEY))
    ).scalar_one_or_none()
    value = settings.model_dump()
    if row:
        row.value = value
    else:
        session.add(AppSetting(key=SETTINGS_KEY, value=value))
    await session.flush()
    return settings


def _greek_fee_per_night(night: date, stars: float | None) -> float:
    season = "high" if 4 <= night.month <= 10 else "low"
    category = 3 if stars is None else max(2, min(5, int(round(stars))))
    return GREECE_FEE_EUR[season][category]


def _item(key: str, label: str, amount: float, kind: str, note: str | None = None) -> dict:
    return {"key": key, "label": label, "amount_pln": round(amount, 2), "kind": kind, "note": note}


def calculate_trip_cost(offer, settings: TripCostSettings, rates: dict) -> dict:
    """Breakdown for one offer. ``offer`` needs the Offer model's attributes."""
    adults = int(offer.adults or 0)
    children = int(offer.children or 0)
    travellers = max(adults + children, 1)
    nights = int(offer.duration_nights or 0)
    calendar_days = max((offer.return_date - offer.departure_date).days + 1, 1)
    country = fold(offer.country)
    items: list[dict] = []
    warnings: list[str] = []

    airport = settings.airports.get(offer.departure_city) or settings.default_airport
    if airport is None:
        warnings.append(
            f"Brak kosztu dojazdu i parkingu dla lotniska {offer.departure_city}: "
            "ustaw go w /api/trip-cost/settings."
        )
    else:
        if airport.transport_round_trip_pln:
            items.append(_item("airport_transport", f"Dojazd na lotnisko {offer.departure_city}",
                               airport.transport_round_trip_pln, "assumption"))
        if airport.parking_per_day_pln:
            items.append(_item(
                "parking", f"Parking ({calendar_days} dni)",
                airport.parking_per_day_pln * calendar_days, "assumption",
                f"{airport.parking_per_day_pln:g} zł/doba",
            ))

    if settings.checked_bag_per_person_pln:
        items.append(_item("baggage", "Bagaż rejestrowany",
                           settings.checked_bag_per_person_pln * travellers, "assumption"))

    tips_rate = next(
        (v for k, v in settings.tips_per_person_per_day_pln.items() if fold(k) == country),
        settings.default_tips_per_person_per_day_pln,
    )
    if tips_rate and adults and nights:
        items.append(_item("tips", f"Napiwki ({adults} dor. x {nights} dni)",
                           tips_rate * adults * nights, "assumption", f"{tips_rate:g} zł/os./dzień"))

    if settings.extra_per_person_pln:
        items.append(_item("extra", "Inne (na osobę)", settings.extra_per_person_pln * travellers,
                           "assumption"))

    if settings.include_visa and country == "egipt":
        region = fold(offer.region)
        city = fold(offer.city)
        sinai = any(r in region or r in city for r in SINAI_REGIONS)
        if sinai and nights < SINAI_FREE_DAYS:
            warnings.append(
                "Sharm el-Sheikh: przy pobycie tylko na wybrzeżu Synaju do 14 dni wystarczy darmowa "
                "pieczątka „Sinai only”; wycieczki poza Synaj wymagają płatnej wizy (30 USD)."
            )
        else:
            items.append(_item(
                "visa", f"Wiza do Egiptu ({travellers} os. x {EGYPT_VISA_USD:g} USD)",
                EGYPT_VISA_USD * travellers * rates["USD"], "rule",
                f"Kurs USD {rates['USD']:.4f} ({rates.get('source')})",
            ))

    if settings.include_local_taxes and country == "grecja" and nights:
        rooms = max(1, math.ceil(adults / 2))
        eur = sum(
            _greek_fee_per_night(offer.departure_date + timedelta(days=i), offer.hotel_stars)
            for i in range(nights)
        ) * rooms
        note = f"{rooms} pokój/pokoje, kurs EUR {rates['EUR']:.4f} ({rates.get('source')})"
        if offer.hotel_stars is None:
            note += "; kategoria hotelu nieznana, liczone jak 3*"
        items.append(_item("local_tax", "Opłata klimatyczna w Grecji (płatna w hotelu)",
                           eur * rates["EUR"], "rule", note))

    base = float(offer.price_total)
    extras = round(sum(i["amount_pln"] for i in items), 2)
    total = round(base + extras, 2)
    return {
        "currency": "PLN",
        "package_price": round(base, 2),
        "extras_total": extras,
        "total": total,
        "total_per_person": round(total / travellers, 2),
        "extras_pct": round(extras / base * 100, 1) if base else None,
        "items": items,
        "warnings": warnings,
        "fx": rates,
    }
