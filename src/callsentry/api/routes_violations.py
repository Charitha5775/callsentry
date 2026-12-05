"""Compliance violations query and filtering routes."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.api.deps import get_db_session, require_read
from callsentry.audit.service import list_violations
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/violations", tags=["violations"])


@router.get("")
async def get_violations(
    agent_id: Optional[str] = None,
    call_id: Optional[str] = None,
    severity: Optional[str] = None,
    category: Optional[str] = None,
    evaluation_status: Optional[str] = None,
    policy_profile: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    return await list_violations(
        session=session,
        agent_id=agent_id,
        call_id=call_id,
        severity=severity,
        category=category,
        evaluation_status=evaluation_status,
        policy_profile=policy_profile,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
