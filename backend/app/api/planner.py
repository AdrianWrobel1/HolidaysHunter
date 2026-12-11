"""AI Trip Planner API."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.planner.schemas import PlannerRequest, PlannerResponse, PlannerStatus
from app.planner.service import plan_trip, planner_status

router = APIRouter(prefix="/api/planner", tags=["planner"])


@router.get("/status", response_model=PlannerStatus)
async def planner_status_endpoint() -> PlannerStatus:
    """Whether Gemini is configured (without it the planner uses rules)."""
    return planner_status()


@router.post("", response_model=PlannerResponse)
async def plan_trip_endpoint(
    req: PlannerRequest, session: AsyncSession = Depends(get_session)
) -> PlannerResponse:
    """Natural-language wish -> real offers from the database, ranked and explained."""
    return await plan_trip(session, req)
