"""Policy registry CRUD and policy change audit history routes."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.api.deps import get_db_session, require_policy_write, require_read
from callsentry.compliance.registry import (
    InvalidPolicyConfigurationError,
    create_rule,
    list_all_rules,
    update_rule,
)
from callsentry.db.models import PolicyAuditHistoryRecord
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])


class CreatePolicyRuleRequest(BaseModel):
    rule_id: str = Field(..., min_length=2, max_length=64)
    policy_profile: str = Field(..., min_length=2, max_length=64)
    category: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(..., min_length=2)
    severity: str = Field(..., min_length=2, max_length=16)
    detection_method: str = Field(default="DETERMINISTIC_REGEX")
    patterns: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    speaker_scope: str = Field(default="ANY")
    weight: float = Field(default=1.0, ge=0.1, le=2.0)
    recommended_remediation: str = Field(default="Escalate to compliance team.")
    policy_reference: str = Field(default="CUSTOM-POLICY")
    enabled: bool = True
    reason: str = Field(default="Created via API")


class UpdatePolicyRuleRequest(BaseModel):
    policy_profile: Optional[str] = None
    category: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    severity: Optional[str] = None
    detection_method: Optional[str] = None
    patterns: Optional[List[str]] = None
    keywords: Optional[List[str]] = None
    speaker_scope: Optional[str] = None
    weight: Optional[float] = Field(default=None, ge=0.1, le=2.0)
    recommended_remediation: Optional[str] = None
    policy_reference: Optional[str] = None
    enabled: Optional[bool] = None
    reason: str = Field(default="Updated via API")


@router.get("")
async def get_policies(
    policy_profile: Optional[str] = None,
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    rules = await list_all_rules(session, policy_profile=policy_profile)
    return {
        "total": len(rules),
        "items": [
            {
                "rule_id": r.rule_id,
                "policy_profile": r.policy_profile,
                "category": r.category,
                "name": r.name,
                "description": r.description,
                "severity": r.severity,
                "detection_method": r.detection_method,
                "patterns": r.patterns_json,
                "keywords": r.keywords_json,
                "speaker_scope": r.speaker_scope,
                "weight": r.weight,
                "recommended_remediation": r.recommended_remediation,
                "policy_reference": r.policy_reference,
                "enabled": r.enabled,
                "version": r.version,
                "updated_at": r.updated_at.isoformat(),
            }
            for r in rules
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_policy(
    payload: CreatePolicyRuleRequest,
    principal: Principal = Depends(require_policy_write),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        rec = await create_rule(
            session=session,
            payload=payload.model_dump(exclude={"reason"}),
            actor=principal.subject,
            reason=payload.reason,
        )
    except InvalidPolicyConfigurationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"rule_id": rec.rule_id, "version": rec.version, "enabled": rec.enabled}


@router.patch("/{rule_id}")
async def patch_policy(
    rule_id: str,
    payload: UpdatePolicyRuleRequest,
    principal: Principal = Depends(require_policy_write),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        rec = await update_rule(
            session=session,
            rule_id=rule_id,
            updates=payload.model_dump(exclude={"reason"}, exclude_none=True),
            actor=principal.subject,
            reason=payload.reason,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidPolicyConfigurationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"rule_id": rec.rule_id, "version": rec.version, "enabled": rec.enabled}


@router.get("/history")
async def get_policy_history(
    rule_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    stmt = select(PolicyAuditHistoryRecord).order_by(desc(PolicyAuditHistoryRecord.changed_at)).limit(limit)
    if rule_id:
        stmt = stmt.where(PolicyAuditHistoryRecord.rule_id == rule_id)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": h.id,
                "rule_id": h.rule_id,
                "action": h.action,
                "version": h.version,
                "changed_by": h.changed_by,
                "reason": h.reason,
                "previous_state": h.previous_state,
                "new_state": h.new_state,
                "changed_at": h.changed_at.isoformat(),
            }
            for h in rows
        ],
    }
