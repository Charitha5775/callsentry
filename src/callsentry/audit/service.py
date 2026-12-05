"""Structured audit trail and evidence exploration queries."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.db.models import (
    AuditLogRecord,
    CallRecord,
    CallStateTransitionRecord,
    EventRecord,
    ProcessingJobRecord,
    ViolationRecord,
)


async def list_calls(
    session: AsyncSession,
    agent_id: Optional[str] = None,
    call_id: Optional[str] = None,
    status: Optional[str] = None,
    compliance_status: Optional[str] = None,
    policy_profile: Optional[str] = None,
    risk_level: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    stmt = select(CallRecord)
    count_stmt = select(func.count(CallRecord.call_id))

    filters = []
    if agent_id:
        filters.append(CallRecord.agent_id == agent_id)
    if call_id:
        filters.append(CallRecord.call_id.ilike(f"%{call_id}%"))
    if status:
        filters.append(CallRecord.status == status)
    if compliance_status:
        filters.append(CallRecord.compliance_status == compliance_status)
    if policy_profile:
        filters.append(CallRecord.policy_profile == policy_profile)
    if risk_level:
        filters.append(CallRecord.risk_level == risk_level)
    if date_from:
        filters.append(CallRecord.started_at >= date_from)
    if date_to:
        filters.append(CallRecord.started_at <= date_to)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int((await session.execute(count_stmt)).scalar_one())
    rows = (
        await session.execute(
            stmt.order_by(desc(CallRecord.last_event_at)).offset(offset).limit(limit)
        )
    ).scalars().all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "call_id": c.call_id,
                "agent_id": c.agent_id,
                "session_id": c.session_id,
                "policy_profile": c.policy_profile,
                "status": c.status,
                "compliance_status": c.compliance_status,
                "risk_score": c.risk_score,
                "risk_level": c.risk_level,
                "has_critical_violation": c.has_critical_violation,
                "event_count": c.event_count,
                "violation_count": c.violation_count,
                "is_synthetic_demo": c.is_synthetic_demo,
                "started_at": c.started_at.isoformat(),
                "last_event_at": c.last_event_at.isoformat(),
                "ended_at": c.ended_at.isoformat() if c.ended_at else None,
            }
            for c in rows
        ],
    }


async def get_call_audit_detail(session: AsyncSession, call_id: str) -> Optional[Dict[str, Any]]:
    call = await session.get(CallRecord, call_id)
    if call is None:
        return None

    events = (
        await session.execute(
            select(EventRecord)
            .where(EventRecord.call_id == call_id)
            .order_by(EventRecord.sequence_no.asc(), EventRecord.event_timestamp.asc())
        )
    ).scalars().all()

    violations = (
        await session.execute(
            select(ViolationRecord)
            .where(ViolationRecord.call_id == call_id)
            .order_by(ViolationRecord.detected_at.asc())
        )
    ).scalars().all()

    transitions = (
        await session.execute(
            select(CallStateTransitionRecord)
            .where(CallStateTransitionRecord.call_id == call_id)
            .order_by(CallStateTransitionRecord.transitioned_at.asc())
        )
    ).scalars().all()

    audit_logs = (
        await session.execute(
            select(AuditLogRecord)
            .where(AuditLogRecord.call_id == call_id)
            .order_by(AuditLogRecord.created_at.asc())
        )
    ).scalars().all()

    jobs = (
        await session.execute(
            select(ProcessingJobRecord).where(ProcessingJobRecord.call_id == call_id)
        )
    ).scalars().all()
    job_by_event = {j.event_id: j for j in jobs}

    return {
        "call": {
            "call_id": call.call_id,
            "agent_id": call.agent_id,
            "session_id": call.session_id,
            "policy_profile": call.policy_profile,
            "status": call.status,
            "compliance_status": call.compliance_status,
            "risk_score": call.risk_score,
            "risk_level": call.risk_level,
            "has_critical_violation": call.has_critical_violation,
            "event_count": call.event_count,
            "violation_count": call.violation_count,
            "is_synthetic_demo": call.is_synthetic_demo,
            "version": call.version,
            "started_at": call.started_at.isoformat(),
            "last_event_at": call.last_event_at.isoformat(),
            "ended_at": call.ended_at.isoformat() if call.ended_at else None,
            "metadata": call.metadata_json,
        },
        "events": [
            {
                "event_id": e.event_id,
                "sequence_no": e.sequence_no,
                "timestamp": e.event_timestamp.isoformat(),
                "speaker": e.speaker,
                "event_type": e.event_type,
                "transcript_masked": e.transcript_masked,
                "processing_status": e.processing_status,
                "out_of_order": e.out_of_order,
                "rules_evaluated_count": e.rules_evaluated_count,
                "processing_latency_ms": e.processing_latency_ms,
                "outcome_summary": e.outcome_summary,
                "trace_id": e.trace_id,
                "job_attempts": job_by_event[e.event_id].attempts if e.event_id in job_by_event else 0,
                "job_status": job_by_event[e.event_id].status if e.event_id in job_by_event else "UNKNOWN",
            }
            for e in events
        ],
        "violations": [
            {
                "violation_uid": v.violation_uid,
                "event_id": v.event_id,
                "rule_id": v.rule_id,
                "category": v.category,
                "severity": v.severity,
                "evaluation_status": v.evaluation_status,
                "detection_method": v.detection_method,
                "risk_score": v.risk_score,
                "confidence": v.confidence,
                "evidence": v.evidence,
                "description": v.description,
                "recommended_remediation": v.recommended_remediation,
                "policy_reference": v.policy_reference,
                "detected_at": v.detected_at.isoformat(),
            }
            for v in violations
        ],
        "state_transitions": [
            {
                "event_id": t.event_id,
                "from_status": t.from_status,
                "to_status": t.to_status,
                "reason": t.reason,
                "transitioned_at": t.transitioned_at.isoformat(),
            }
            for t in transitions
        ],
        "audit_timeline": [
            {
                "audit_uid": a.audit_uid,
                "event_id": a.event_id,
                "action": a.action,
                "actor": a.actor,
                "details": a.details_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in audit_logs
        ],
    }


async def list_violations(
    session: AsyncSession,
    agent_id: Optional[str] = None,
    call_id: Optional[str] = None,
    severity: Optional[str] = None,
    category: Optional[str] = None,
    evaluation_status: Optional[str] = None,
    policy_profile: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    stmt = select(ViolationRecord)
    count_stmt = select(func.count(ViolationRecord.id))
    filters = []
    if agent_id:
        filters.append(ViolationRecord.agent_id == agent_id)
    if call_id:
        filters.append(ViolationRecord.call_id == call_id)
    if severity:
        filters.append(ViolationRecord.severity == severity.upper())
    if category:
        filters.append(ViolationRecord.category == category.upper())
    if evaluation_status:
        filters.append(ViolationRecord.evaluation_status == evaluation_status.upper())
    if policy_profile:
        filters.append(ViolationRecord.policy_profile == policy_profile)
    if date_from:
        filters.append(ViolationRecord.detected_at >= date_from)
    if date_to:
        filters.append(ViolationRecord.detected_at <= date_to)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int((await session.execute(count_stmt)).scalar_one())
    rows = (
        await session.execute(
            stmt.order_by(desc(ViolationRecord.detected_at)).offset(offset).limit(limit)
        )
    ).scalars().all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "violation_uid": v.violation_uid,
                "call_id": v.call_id,
                "event_id": v.event_id,
                "agent_id": v.agent_id,
                "rule_id": v.rule_id,
                "policy_profile": v.policy_profile,
                "category": v.category,
                "severity": v.severity,
                "evaluation_status": v.evaluation_status,
                "detection_method": v.detection_method,
                "risk_score": v.risk_score,
                "confidence": v.confidence,
                "evidence": v.evidence,
                "description": v.description,
                "recommended_remediation": v.recommended_remediation,
                "policy_reference": v.policy_reference,
                "is_synthetic_demo": v.is_synthetic_demo,
                "detected_at": v.detected_at.isoformat(),
            }
            for v in rows
        ],
    }
