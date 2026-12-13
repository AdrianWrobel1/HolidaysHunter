from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from typing import Any

from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import inspect as sa_inspect


class PriceHistoryResponse(BaseModel):
    """Single price history entry."""

    id: UUID
    price_total: Decimal
    price_per_person: Decimal
    recorded_at: datetime

    model_config = {"from_attributes": True}


class OfferResponse(BaseModel):
    """API response schema for a single offer in list view."""

    id: UUID
    external_id: str
    provider: str

    title: str
    country: str
    region: str | None
    city: str | None

    hotel_name: str
    hotel_stars: float | None
    hotel_rating: float | None

    departure_date: date
    return_date: date
    duration_nights: int
    departure_city: str

    adults: int
    children: int
    # "" = agency's default listing (2 adults); else priced for this family (app.core.party)
    party_key: str = ""
    child_ages: list[int] | None = None

    @field_validator("party_key", mode="before")
    @classmethod
    def _party_key(cls, v: object) -> str:
        return v if isinstance(v, str) else ""

    @field_validator("child_ages", mode="before")
    @classmethod
    def _child_ages(cls, v: object) -> list[int] | None:
        return [int(a) for a in v] if isinstance(v, list) else None

    meal_type: str
    transport_type: str

    price_total: Decimal
    price_per_person: Decimal
    currency: str

    offer_url: str | None = None
    image_url: str | None

    travel_score: int | None
    deal_score: int | None = None
    # label, confidence, discount_pct, market_ppn, comparables, history, reasons
    deal_details: dict | None = None
    is_available: bool

    # When an import last confirmed this price (the app locks old prices).
    last_seen_at: datetime | None = None
    outbound_time: str | None = None
    return_time: str | None = None
    # One name per airport ("Warszawa - Chopin" -> "Warszawa"), see app.core.airports
    departure_airport: str | None = None
    # {pct, amount_pp, usual_pp, comparables, confidence, lowest_days, proof}; None = no market data
    value: dict | None = None
    # [{code, label}] small warnings shown as icons on the card
    warnings: list[dict] = []
    # deal model v2: buy-now/wait forecast {p:{drop,flat,rise,gone}, recommendation{...}, ...}
    forecast: dict | None = None
    # usable holiday days given flight times {effective_days, lost_days, per_day_pp}
    flight: dict | None = None
    # available | gone_variant | gone_hotel | departed
    availability_status: str | None = None
    # last re-check at the agency (app.deals.verify): confirmed | changed | gone | unverifiable
    price_check_status: str | None = None
    price_checked_at: datetime | None = None
    price_check_details: dict | None = None
    # Hotel facts (app.hotels): facility tags (union over agencies), metres to the nearest
    # OpenStreetMap beach, driving minutes from the airport. None = unknown / not checked yet.
    hotel_tags: list[str] | None = None
    beach_m: int | None = None
    transfer_min: int | None = None

    model_config = {"from_attributes": True}

    @model_validator(mode="before")
    @classmethod
    def _computed(cls, data: Any) -> Any:
        """From an Offer row: copy the columns and add value, warnings and airport name."""
        if isinstance(data, dict):
            return data
        from app.core.airports import canonical_airport
        from app.deals.value import flight_quality, offer_value, offer_warnings

        computed = {"departure_airport", "value", "warnings", "forecast", "flight"}
        out = {
            name: getattr(data, name)
            for name in cls.model_fields
            if name not in computed and hasattr(data, name)
        }
        # columns added later may be missing or faked on test doubles
        for name, kind in (
            ("outbound_time", str), ("return_time", str), ("last_seen_at", datetime),
            ("availability_status", str), ("price_check_status", str),
            ("price_checked_at", datetime), ("price_check_details", dict),
        ):
            if not isinstance(out.get(name), kind):
                out[name] = None
        state = sa_inspect(data, raiseerr=False)
        history = None
        if state is not None and "price_history" not in state.unloaded:
            history = list(data.price_history or [])
        city = getattr(data, "departure_city", None)
        out["departure_airport"] = canonical_airport(city) if isinstance(city, str) else None
        try:
            out["value"] = offer_value(data, history=history)
            out["warnings"] = offer_warnings(data)
            out["flight"] = flight_quality(data)
        except (TypeError, ValueError, AttributeError):
            out["value"], out["warnings"], out["flight"] = None, [], None
        details = getattr(data, "deal_details", None)
        fc = details.get("forecast") if isinstance(details, dict) else None
        out["forecast"] = fc if isinstance(fc, dict) else None
        return out


class OfferDetailResponse(OfferResponse):
    """Extended offer response with price history and computed fields."""

    first_seen_at: datetime
    last_seen_at: datetime
    price_history: list[PriceHistoryResponse]
    price_change_pct: float | None
    days_available: int


class OffersListResponse(BaseModel):
    """Paginated response for the offers list."""

    offers: list[OfferResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class FilterOptionsResponse(BaseModel):
    """Available filter values for the Explorer UI."""

    countries: list[str]
    regions: list[str]
    country_regions: dict[str, list[str]] = {}
    departure_cities: list[str]
    # canonical airport -> provider spellings it covers
    departure_airports: dict[str, list[str]] = {}
    # available offers per country (for "popular" picks)
    country_counts: dict[str, int] = {}
    providers: list[str]
    meal_types: list[str]
    transport_types: list[str]


# --- Travel Profiles ---


class TravelProfileCreate(BaseModel):
    """Schema for creating a new travel profile."""

    name: str
    countries: list[str] | None = None
    regions: list[str] | None = None
    departure_cities: list[str] | None = None
    date_from: date | None = None
    date_to: date | None = None
    duration_min: int | None = None
    duration_max: int | None = None
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    adults: int | None = None
    children: int | None = None
    hotel_stars_min: float | None = None
    hotel_rating_min: float | None = None
    min_value_pct: float | None = None
    meal_types: list[str] | None = None
    providers: list[str] | None = None
    transport_types: list[str] | None = None
    notification_policy: str | None = "HIGH_AND_MUST_SEE"


class TravelProfileUpdate(BaseModel):
    """Schema for updating a travel profile. All fields optional."""

    name: str | None = None
    countries: list[str] | None = None
    regions: list[str] | None = None
    departure_cities: list[str] | None = None
    date_from: date | None = None
    date_to: date | None = None
    duration_min: int | None = None
    duration_max: int | None = None
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    adults: int | None = None
    children: int | None = None
    hotel_stars_min: float | None = None
    hotel_rating_min: float | None = None
    min_value_pct: float | None = None
    meal_types: list[str] | None = None
    providers: list[str] | None = None
    transport_types: list[str] | None = None
    notification_policy: str | None = None
    is_active: bool | None = None


class TravelProfileResponse(BaseModel):
    """API response schema for a travel profile."""

    id: UUID
    name: str
    countries: list[str] | None
    regions: list[str] | None
    departure_cities: list[str] | None
    date_from: date | None
    date_to: date | None
    duration_min: int | None
    duration_max: int | None
    budget_min: Decimal | None
    budget_max: Decimal | None
    adults: int | None
    children: int | None
    hotel_stars_min: float | None
    hotel_rating_min: float | None = None
    min_value_pct: float | None = None
    meal_types: list[str] | None
    providers: list[str] | None
    transport_types: list[str] | None = None
    notification_policy: str = "HIGH_AND_MUST_SEE"
    is_active: bool
    search_profile_id: str = "main"
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Alerts ---


class AlertEventResponse(BaseModel):
    """API response schema for an alert event."""

    id: UUID
    offer_id: UUID
    profile_id: UUID | None
    alert_type: str
    message: str
    priority_score: float | None = None
    priority_level: str | None = None
    reasons_json: dict | list | None = None
    metadata_json: dict | None
    is_read: bool
    triggered_at: datetime

    model_config = {"from_attributes": True}


class AlertsListResponse(BaseModel):
    """Paginated response for alert events."""

    alerts: list[AlertEventResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# --- Seasonal Analytics V2 ---


class SeasonalExecutiveSummary(BaseModel):
    cheapest_month: dict | None = None
    most_expensive_month: dict | None = None
    potential_savings: dict | None = None
    best_value_month: dict | None = None
    biggest_price_drop: dict | None = None


class MonthlyHeatmapItem(BaseModel):
    month: int
    month_name: str
    season: str
    avg_price: float
    median_price: float
    min_price: float
    max_price: float
    p10: float
    p25: float
    p75: float
    p90: float
    offer_count: int
    avg_deal_score: float
    avg_value_score: float
    price_level: str  # low | medium | high


class PriceTrendPoint(BaseModel):
    period: str
    month: int
    month_name: str
    avg: float
    median: float
    min: float
    max: float
    p10: float
    p25: float
    p75: float
    p90: float
    count: int


class DistributionBucket(BaseModel):
    range_min: float
    range_max: float
    label: str
    count: int


class BoxPlotData(BaseModel):
    min: float
    p25: float
    median: float
    p75: float
    max: float
    mean: float


class PriceDistribution(BaseModel):
    buckets: list[DistributionBucket]
    box_plot: BoxPlotData
    market_median: float
    best_deals_threshold: float


class SeasonalityScore(BaseModel):
    score: int
    level: str
    description: str


class LeadTimeBreakdown(BaseModel):
    window: str
    avg_price: float
    count: int


class BestTimeToBuy(BaseModel):
    recommendation: str  # BUY_NOW | WAIT | TOO_EARLY | TOO_LATE
    title: str
    explanation: str
    estimated_savings_pct: float
    lead_time_breakdown: list[LeadTimeBreakdown]


class RegionalStat(BaseModel):
    country: str
    region: str | None
    avg_price: float
    median_price: float
    cheapest_month_name: str
    most_expensive_month_name: str
    seasonality_score: int
    avg_deal_score: float
    avg_value_score: float
    offer_count: int


class ProviderStat(BaseModel):
    provider: str
    avg_price: float
    median_price: float
    avg_deal_score: float
    avg_value_score: float
    cheapest_month_name: str
    offer_count: int


class MonthlyTransportItem(BaseModel):
    month: int
    month_name: str
    flight_avg: float
    self_avg: float


class TransportAnalysis(BaseModel):
    flight_avg_price: float | None
    self_transport_avg_price: float | None
    flight_premium: float | None
    transport_split: dict[str, int]
    monthly_comparison: list[MonthlyTransportItem]


class PriceForecast(BaseModel):
    next_month_name: str
    expected_price: float
    confidence_pct: int
    trend_direction: str  # ↓↓ | ↓ | → | ↑ | ↑↑
    summary: str


class EmptyStateDiagnostics(BaseModel):
    has_data: bool
    reason: str | None = None
    conflicting_filters: list[str] = []
    suggested_countries: list[str] = []


class SeasonalAnalyticsResponse(BaseModel):
    total_offers_analyzed: int
    active_filters: dict
    executive_summary: SeasonalExecutiveSummary
    monthly_heatmap: list[MonthlyHeatmapItem]
    price_trends: list[PriceTrendPoint]
    price_distribution: PriceDistribution
    seasonality_score: SeasonalityScore
    best_time_to_buy: BestTimeToBuy
    regional_comparison: list[RegionalStat]
    provider_comparison: list[ProviderStat]
    transport_analysis: TransportAnalysis
    price_forecast: PriceForecast
    smart_insights: list[str]
    diagnostics: EmptyStateDiagnostics


