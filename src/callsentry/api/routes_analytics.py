"""Analytics, trends, and agent performance reporting routes."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.analytics.service import (
    get_agent_performance,
    get_overview_metrics,
    get_violation_trends,
)
from callsentry.api.deps import get_db_session, require_read
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/overview")
async def analytics_overview(
    include_synthetic: bool = Query(default=True),
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    return await get_overview_metrics(session, include_synthetic=include_synthetic)


@router.get("/trends")
async def analytics_trends(
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    return {"items": await get_violation_trends(session)}


@router.get("/agents")
async def analytics_agents(
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    return {"items": await get_agent_performance(session)}
