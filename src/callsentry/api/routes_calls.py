"""Call monitoring and full call audit trail explorer routes."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.api.deps import get_db_session, require_read
from callsentry.audit.service import get_call_audit_detail, list_calls
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/calls", tags=["calls"])


@router.get("")
async def get_calls(
    agent_id: Optional[str] = None,
    call_id: Optional[str] = None,
    status: Optional[str] = None,
    compliance_status: Optional[str] = None,
    policy_profile: Optional[str] = None,
    risk_level: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    return await list_calls(
        session=session,
        agent_id=agent_id,
        call_id=call_id,
        status=status,
        compliance_status=compliance_status,
        policy_profile=policy_profile,
        risk_level=risk_level,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get("/{call_id}/audit")
async def get_call_audit(
    call_id: str,
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    detail = await get_call_audit_detail(session=session, call_id=call_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Call '{call_id}' not found")
    return detail
