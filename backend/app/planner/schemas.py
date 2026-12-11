"""Planner request/response models and the validated search criteria."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import MealType

MEAL_VALUES = [m.value for m in MealType if m is not MealType.UNKNOWN]

MEAL_LABELS_PL = {
    "all_inclusive": "all inclusive",
    "full_board": "pełne wyżywienie",
    "half_board": "śniadania i obiadokolacje",
    "bed_and_breakfast": "śniadania",
    "self_catering": "bez wyżywienia",
    "unknown": "wyżywienie nieznane",
}


class TripCriteria(BaseModel):
    """Search criteria after validation. Every field is optional: None = no filter."""

    countries: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    departure_cities: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    duration_min: int | None = None
    duration_max: int | None = None
    budget: Decimal | None = None
    budget_basis: Literal["per_person", "total"] = "per_person"
    adults: int = 2
    children: int = 0
    meal_types: list[str] = Field(default_factory=list)
    hotel_stars_min: float | None = None
    hotel_rating_min: float | None = None
    # Approximate average daily max temperature the destination should reach.
    min_temp_c: int | None = None
    # Wishes the database can't check (e.g. "blisko plaży", "aquapark").
    unsupported_wishes: list[str] = Field(default_factory=list)

    @property
    def persons(self) -> int:
        return max(1, self.adults + self.children)


class PlannerRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=600)
    limit: int = Field(5, ge=1, le=10)
    explain: bool = True


class ScoreBreakdown(BaseModel):
    score: float = Field(..., description="0-100, higher is better")
    deal_pct: float | None = Field(
        None, description="How much cheaper per night than the median of similar offers (%)"
    )
    median_price_per_night: Decimal | None = None
    comparable_count: int = 0
    comparable_basis: str | None = None
    rating_component: float
    deal_component: float


class PlannerOffer(BaseModel):
    ref: str = Field(..., description="Short reference used in the explanation, e.g. O1")
    id: UUID
    provider: str
    title: str
    hotel_name: str
    country: str
    region: str | None
    city: str | None
    hotel_stars: float | None
    hotel_rating: float | None
    departure_date: date
    return_date: date
    duration_nights: int
    departure_city: str
    meal_type: str
    price_per_person: Decimal
    price_total: Decimal
    price_for_group: Decimal = Field(
        ..., description="price_per_person x requested persons (children priced as adults)"
    )
    currency: str
    offer_url: str | None
    image_url: str | None
    approx_max_temp_c: int | None = None
    lowest_seen_price_per_person: Decimal | None = None
    first_seen_price_per_person: Decimal | None = None
    over_budget: bool = False
    ranking: ScoreBreakdown
    why: str = ""
    watch_out: str = ""


class PlannerResponse(BaseModel):
    query: str
    criteria: TripCriteria
    criteria_source: Literal["gemini", "rules"]
    relaxations: list[str] = Field(default_factory=list)
    candidates_count: int
    offers: list[PlannerOffer]
    summary: str
    explanation_source: Literal["gemini", "rules"]
    warnings: list[str] = Field(default_factory=list)


class PlannerStatus(BaseModel):
    gemini_configured: bool
    model: str | None
