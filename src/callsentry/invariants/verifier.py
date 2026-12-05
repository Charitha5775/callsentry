"""Executable verification of all 10 mandatory CallSentry system invariants."""

from dataclasses import dataclass
from typing import Any, Dict, List

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.db.models import (
    AuditLogRecord,
    CallRecord,
    CallStateTransitionRecord,
    EventRecord,
    PolicyAuditHistoryRecord,
    PolicyRuleRecord,
    ProcessingJobRecord,
    ViolationRecord,
)
from callsentry.pipeline.state_machine import ALLOWED_TRANSITIONS, VALID_CALL_STATES


@dataclass
class InvariantResult:
    invariant_id: str
    name: str
    passed: bool
    violation_count: int
    details: str


async def verify_all_invariants(session: AsyncSession) -> List[InvariantResult]:
    """Run executable checks across persisted state for all 10 mandatory invariants."""
    results: List[InvariantResult] = []

    # INV-1: Every accepted event must have a traceable processing outcome (job + status).
    missing_jobs = (
        await session.execute(
            select(func.count(EventRecord.event_id))
            .outerjoin(ProcessingJobRecord, EventRecord.event_id == ProcessingJobRecord.event_id)
            .where(ProcessingJobRecord.id.is_(None))
        )
    ).scalar_one()
    bad_completed = (
        await session.execute(
            select(func.count(EventRecord.event_id)).where(
                EventRecord.processing_status == "COMPLETED",
                or_(EventRecord.processed_at.is_(None), EventRecord.outcome_summary.is_(None)),
            )
        )
    ).scalar_one()
    inv1_bad = int(missing_jobs) + int(bad_completed)
    results.append(
        InvariantResult(
            invariant_id="INV-01",
            name="Every accepted event has a traceable processing outcome",
            passed=inv1_bad == 0,
            violation_count=inv1_bad,
            details=f"events_without_job={missing_jobs}, completed_without_outcome={bad_completed}",
        )
    )

    # INV-2: Duplicate events must not produce duplicate audit records or duplicate violations.
    dup_violations = (
        await session.execute(
            select(func.count()).select_from(
                select(ViolationRecord.event_id, ViolationRecord.rule_id)
                .group_by(ViolationRecord.event_id, ViolationRecord.rule_id)
                .having(func.count() > 1)
                .subquery()
            )
        )
    ).scalar_one()
    dup_jobs = (
        await session.execute(
            select(func.count()).select_from(
                select(ProcessingJobRecord.event_id)
                .group_by(ProcessingJobRecord.event_id)
                .having(func.count() > 1)
                .subquery()
            )
        )
    ).scalar_one()
    inv2_bad = int(dup_violations) + int(dup_jobs)
    results.append(
        InvariantResult(
            invariant_id="INV-02",
            name="Duplicate events do not produce duplicate audit records",
            passed=inv2_bad == 0,
            violation_count=inv2_bad,
            details=f"duplicate_event_rule_violations={dup_violations}, duplicate_jobs={dup_jobs}",
        )
    )

    # INV-3: Every confirmed violation must contain non-empty evidence.
    empty_evidence = (
        await session.execute(
            select(func.count(ViolationRecord.id)).where(
                ViolationRecord.evaluation_status == "CONFIRMED",
                or_(ViolationRecord.evidence.is_(None), func.length(func.trim(ViolationRecord.evidence)) == 0),
            )
        )
    ).scalar_one()
    results.append(
        InvariantResult(
            invariant_id="INV-03",
            name="Every confirmed violation contains evidence",
            passed=int(empty_evidence) == 0,
            violation_count=int(empty_evidence),
            details=f"confirmed_without_evidence={empty_evidence}",
        )
    )

    # INV-4: Critical violations cannot silently disappear (call must reflect critical flag & status).
    calls_with_crit = (
        await session.execute(
            select(ViolationRecord.call_id)
            .where(
                ViolationRecord.severity == "CRITICAL",
                ViolationRecord.evaluation_status == "CONFIRMED",
            )
            .distinct()
        )
    ).scalars().all()
    unflagged_crit = 0
    if calls_with_crit:
        unflagged_crit = (
            await session.execute(
                select(func.count(CallRecord.call_id)).where(
                    CallRecord.call_id.in_(calls_with_crit),
                    or_(
                        CallRecord.has_critical_violation.is_(False),
                        CallRecord.compliance_status != "CRITICAL_BREACH",
                    ),
                )
            )
        ).scalar_one()
    results.append(
        InvariantResult(
            invariant_id="INV-04",
            name="Critical violations cannot silently disappear",
            passed=int(unflagged_crit) == 0,
            violation_count=int(unflagged_crit),
            details=f"critical_calls_checked={len(calls_with_crit)}, unflagged_calls={unflagged_crit}",
        )
    )

    # INV-5: Call state transitions must follow valid lifecycle rules.
    invalid_states = (
        await session.execute(
            select(func.count(CallRecord.call_id)).where(~CallRecord.status.in_(VALID_CALL_STATES))
        )
    ).scalar_one()
    transitions = (await session.execute(select(CallStateTransitionRecord))).scalars().all()
    illegal_transitions = sum(
        1
        for t in transitions
        if t.from_status not in ALLOWED_TRANSITIONS or t.to_status not in ALLOWED_TRANSITIONS[t.from_status]
    )
    inv5_bad = int(invalid_states) + illegal_transitions
    results.append(
        InvariantResult(
            invariant_id="INV-05",
            name="Call state transitions follow valid lifecycle rules",
            passed=inv5_bad == 0,
            violation_count=inv5_bad,
            details=f"invalid_call_states={invalid_states}, illegal_transitions={illegal_transitions}",
        )
    )

    # INV-6: Concurrent processing must not corrupt event or audit data (count consistency).
    calls = (await session.execute(select(CallRecord))).scalars().all()
    corrupted_counts = 0
    for c in calls:
        actual_events = (
            await session.execute(select(func.count(EventRecord.event_id)).where(EventRecord.call_id == c.call_id))
        ).scalar_one()
        actual_violations = (
            await session.execute(select(func.count(ViolationRecord.id)).where(ViolationRecord.call_id == c.call_id))
        ).scalar_one()
        if int(actual_events) != c.event_count or int(actual_violations) != c.violation_count:
            corrupted_counts += 1
    results.append(
        InvariantResult(
            invariant_id="INV-06",
            name="Concurrent processing preserves call/event/violation integrity",
            passed=corrupted_counts == 0,
            violation_count=corrupted_counts,
            details=f"calls_checked={len(calls)}, mismatched_aggregates={corrupted_counts}",
        )
    )

    # INV-7: Failed processing must not be marked successful.
    mismatched_failed = (
        await session.execute(
            select(func.count(ProcessingJobRecord.id))
            .join(EventRecord, ProcessingJobRecord.event_id == EventRecord.event_id)
            .where(
                ProcessingJobRecord.status.in_(["FAILED", "DEAD_LETTER"]),
                EventRecord.processing_status == "COMPLETED",
            )
        )
    ).scalar_one()
    results.append(
        InvariantResult(
            invariant_id="INV-07",
            name="Failed processing is never marked successful",
            passed=int(mismatched_failed) == 0,
            violation_count=int(mismatched_failed),
            details=f"failed_jobs_marked_completed={mismatched_failed}",
        )
    )

    # INV-8: Reprocessing remains idempotent (reprocessed jobs have no duplicate event-rule violations).
    reprocessed_jobs = (
        await session.execute(
            select(func.count(ProcessingJobRecord.id)).where(ProcessingJobRecord.reprocess_count > 0)
        )
    ).scalar_one()
    results.append(
        InvariantResult(
            invariant_id="INV-08",
            name="Reprocessing remains idempotent",
            passed=int(dup_violations) == 0,
            violation_count=int(dup_violations),
            details=f"reprocessed_jobs={reprocessed_jobs}, duplicate_violations={dup_violations}",
        )
    )

    # INV-9: Every audit finding must reference a valid existing source event and call.
    orphan_violations = (
        await session.execute(
            select(func.count(ViolationRecord.id))
            .outerjoin(EventRecord, ViolationRecord.event_id == EventRecord.event_id)
            .where(EventRecord.event_id.is_(None))
        )
    ).scalar_one()
    orphan_audits = (
        await session.execute(
            select(func.count(AuditLogRecord.id))
            .outerjoin(EventRecord, AuditLogRecord.event_id == EventRecord.event_id)
            .where(EventRecord.event_id.is_(None))
        )
    ).scalar_one()
    inv9_bad = int(orphan_violations) + int(orphan_audits)
    results.append(
        InvariantResult(
            invariant_id="INV-09",
            name="Every audit finding references its source event",
            passed=inv9_bad == 0,
            violation_count=inv9_bad,
            details=f"orphan_violations={orphan_violations}, orphan_audit_logs={orphan_audits}",
        )
    )

    # INV-10: Every policy rule must have an audit history matching its current version.
    rules = (await session.execute(select(PolicyRuleRecord))).scalars().all()
    missing_history = 0
    for r in rules:
        hist_count = (
            await session.execute(
                select(func.count(PolicyAuditHistoryRecord.id)).where(
                    PolicyAuditHistoryRecord.rule_id == r.rule_id,
                    PolicyAuditHistoryRecord.version == r.version,
                )
            )
        ).scalar_one()
        if int(hist_count) == 0:
            missing_history += 1
    results.append(
        InvariantResult(
            invariant_id="INV-10",
            name="Policy changes have complete audit history",
            passed=missing_history == 0,
            violation_count=missing_history,
            details=f"rules_checked={len(rules)}, rules_missing_version_history={missing_history}",
        )
    )

    return results
