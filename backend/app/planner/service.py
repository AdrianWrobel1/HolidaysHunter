"""Planner orchestration: criteria -> selection -> explanation."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.offer import Offer
from app.planner.criteria import (
    CRITERIA_SCHEMA,
    CRITERIA_SYSTEM,
    build_criteria_prompt,
    known_countries,
    parse_with_rules,
    sanitize_criteria,
)
from app.planner.explain import explain
from app.planner.gemini import GeminiError, gemini_enabled, generate_json
from app.planner.schemas import (
    PlannerOffer,
    PlannerRequest,
    PlannerResponse,
    PlannerStatus,
    ScoreBreakdown,
)
from app.planner.selector import select_offers

logger = logging.getLogger(__name__)


def planner_status() -> PlannerStatus:
    return PlannerStatus(
        gemini_configured=gemini_enabled(),
        model=settings.gemini_model if gemini_enabled() else None,
    )


async def _distinct(session: AsyncSession, column) -> list[str]:
    rows = await session.execute(
        select(column).distinct().where(Offer.is_available.is_(True), column.is_not(None))
    )
    return sorted(v for (v,) in rows.all() if v)


async def plan_trip(
    session: AsyncSession, req: PlannerRequest, *, today: date | None = None
) -> PlannerResponse:
    today = today or date.today()
    countries = known_countries(await _distinct(session, Offer.country))
    departure_cities = await _distinct(session, Offer.departure_city)

    warnings: list[str] = []
    criteria_source = "rules"
    raw = None
    if gemini_enabled():
        try:
            raw = await generate_json(
                system=CRITERIA_SYSTEM,
                prompt=build_criteria_prompt(
                    req.query, today=today, countries=countries, departure_cities=departure_cities
                ),
                schema=CRITERIA_SCHEMA,
                temperature=0.0,
            )
            criteria_source = "gemini"
        except GeminiError as exc:
            logger.warning("Planner: Gemini criteria parsing failed, using rules: %s", exc)
            warnings.append("Gemini nie odpowiedział, zapytanie zrozumiałem prostymi regułami.")
    if raw is None:
        raw = parse_with_rules(
            req.query, today=today, countries=countries, departure_cities=departure_cities
        )

    criteria, crit_warnings = sanitize_criteria(
        raw, today=today, countries=countries, departure_cities=departure_cities
    )
    warnings.extend(crit_warnings)

    sel = await select_offers(session, criteria, limit=req.limit, today=today)
    warnings.extend(sel.warnings)

    refs = [f"O{i + 1}" for i in range(len(sel.ranked))]
    summary, texts, explanation_source = await explain(
        req.query, criteria, sel, refs, use_gemini=req.explain and gemini_enabled()
    )

    offers: list[PlannerOffer] = []
    for ref, r in zip(refs, sel.ranked, strict=True):
        o = r.offer
        first_low = sel.history.get(o.id)
        why, watch = texts.get(ref, ("", ""))
        offers.append(
            PlannerOffer(
                ref=ref,
                id=o.id,
                provider=o.provider,
                title=o.title,
                hotel_name=o.hotel_name,
                country=o.country,
                region=o.region,
                city=o.city,
                hotel_stars=float(o.hotel_stars) if o.hotel_stars is not None else None,
                hotel_rating=float(o.hotel_rating) if o.hotel_rating is not None else None,
                departure_date=o.departure_date,
                return_date=o.return_date,
                duration_nights=o.duration_nights,
                departure_city=o.departure_city,
                meal_type=o.meal_type,
                price_per_person=o.price_per_person,
                price_total=o.price_total,
                price_for_group=r.group_price,
                currency=o.currency,
                offer_url=o.offer_url,
                image_url=o.image_url,
                approx_max_temp_c=r.approx_temp,
                first_seen_price_per_person=first_low[0] if first_low else None,
                lowest_seen_price_per_person=first_low[1] if first_low else None,
                over_budget=r.over_budget,
                ranking=ScoreBreakdown(
                    score=r.score,
                    deal_pct=r.deal_pct,
                    median_price_per_night=r.median_ppn,
                    comparable_count=r.comparable_count,
                    comparable_basis=r.comparable_basis,
                    rating_component=r.rating_component,
                    deal_component=r.deal_component,
                ),
                why=why,
                watch_out=watch,
            )
        )

    return PlannerResponse(
        query=req.query,
        criteria=sel.criteria if sel.ranked else criteria,
        criteria_source=criteria_source,
        relaxations=sel.relaxations,
        candidates_count=sel.candidates_count,
        offers=offers,
        summary=summary,
        explanation_source=explanation_source,
        warnings=warnings,
    )
