"""Asynchronous worker pool with call-ordered execution, retries, backoff, DLQ, and recovery."""

import asyncio
import logging
import os
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.compliance.engine import evaluate_event_rules
from callsentry.compliance.registry import get_rules_for_profile
from callsentry.config import get_settings
from callsentry.db.engine import get_session_factory, get_sqlite_lock, is_sqlite_backend
from callsentry.db.models import (
    AuditLogRecord,
    CallRecord,
    CallStateTransitionRecord,
    EventRecord,
    ProcessingJobRecord,
    ViolationRecord,
)
from callsentry.ingestion.service import get_wakeup_event
from callsentry.pipeline.state_machine import compute_next_call_state
from callsentry.risk.engine import RiskItem, aggregate_call_risk
from callsentry.security.pii_masker import decrypt_transcript

logger = logging.getLogger("callsentry.worker")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SimulatedProcessingError(RuntimeError):
    """Injected fault used in reliability and invariant testing."""


async def recover_expired_locks(session: AsyncSession) -> int:
    """Reclaim jobs whose worker crashed while holding a lease."""
    now = utcnow()
    stmt = select(ProcessingJobRecord).where(
        ProcessingJobRecord.status == "PROCESSING",
        ProcessingJobRecord.locked_until.is_not(None),
        ProcessingJobRecord.locked_until < now,
    )
    stale_jobs = (await session.execute(stmt)).scalars().all()
    recovered = 0
    for job in stale_jobs:
        event = await session.get(EventRecord, job.event_id)
        if job.attempts >= job.max_attempts:
            job.status = "DEAD_LETTER"
            job.locked_by = None
            job.locked_until = None
            job.last_error = "Worker lease expired after max attempts; moved to DLQ"
            if event is not None:
                event.processing_status = "DEAD_LETTER"
                event.outcome_summary = job.last_error
        else:
            job.status = "PENDING"
            job.locked_by = None
            job.locked_until = None
            job.available_at = now
            job.last_error = "Recovered from expired worker lock"
            if event is not None and event.processing_status != "COMPLETED":
                event.processing_status = "PENDING"
        recovered += 1
    if recovered:
        await session.flush()
    return recovered


async def claim_next_job(session: AsyncSession, worker_id: str) -> Optional[ProcessingJobRecord]:
    """
    Atomically claim one eligible PENDING job while guaranteeing per-call serial ordering:
    No job is claimed if another job for the same call_id is currently PROCESSING.
    """
    settings = get_settings()
    now = utcnow()

    active_for_call = exists(
        select(ProcessingJobRecord.id).where(
            ProcessingJobRecord.call_id == ProcessingJobRecord.call_id
        )
    )
    # Use alias for correlated subquery checking active PROCESSING jobs for same call_id
    from sqlalchemy.orm import aliased

    p_active = aliased(ProcessingJobRecord)
    has_active_same_call = exists(
        select(p_active.id).where(
            p_active.call_id == ProcessingJobRecord.call_id,
            p_active.status == "PROCESSING",
        )
    )

    candidate_stmt = (
        select(ProcessingJobRecord.id)
        .where(
            ProcessingJobRecord.status == "PENDING",
            ProcessingJobRecord.available_at <= now,
            ~has_active_same_call,
        )
        .order_by(
            ProcessingJobRecord.sequence_no.asc(),
            ProcessingJobRecord.event_timestamp.asc(),
            ProcessingJobRecord.id.asc(),
        )
        .limit(5)
    )

    candidate_ids = (await session.execute(candidate_stmt)).scalars().all()
    if not candidate_ids:
        return None

    lock_until = now + timedelta(seconds=settings.job_lock_timeout_seconds)
    for job_id in candidate_ids:
        upd = (
            update(ProcessingJobRecord)
            .where(
                ProcessingJobRecord.id == job_id,
                ProcessingJobRecord.status == "PENDING",
            )
            .values(
                status="PROCESSING",
                locked_by=worker_id,
                locked_until=lock_until,
                attempts=ProcessingJobRecord.attempts + 1,
                updated_at=now,
            )
        )
        res = await session.execute(upd)
        if res.rowcount == 1:
            job = await session.get(ProcessingJobRecord, job_id)
            return job
    return None


async def process_single_job(
    session: AsyncSession,
    job: ProcessingJobRecord,
    worker_id: str,
) -> Dict[str, object]:
    """Execute compliance rules, persist findings, update call FSM & risk, and finalize job."""
    settings = get_settings()
    start_ns = time.perf_counter_ns()

    event = await session.get(EventRecord, job.event_id)
    if event is None:
        raise RuntimeError(f"Missing EventRecord for job {job.id} ({job.event_id})")

    call = await session.get(CallRecord, event.call_id)
    if call is None:
        raise RuntimeError(f"Missing CallRecord {event.call_id} for event {event.event_id}")

    # Optional fault injection hook for adversarial/recovery testing
    if event.metadata_json.get("_simulate_worker_failure") and job.attempts <= int(
        event.metadata_json.get("_fail_until_attempt", 99)
    ):
        raise SimulatedProcessingError("Simulated worker failure for resilience verification")

    event.processing_status = "PROCESSING"

    # Decrypt evaluation payload; fallback to masked transcript if empty
    raw_transcript = decrypt_transcript(job.encrypted_transcript, settings.jwt_secret)
    if not raw_transcript:
        raw_transcript = event.transcript_masked

    rules = await get_rules_for_profile(session, event.policy_profile)
    findings = evaluate_event_rules(
        transcript=raw_transcript,
        speaker=event.speaker,
        policy_profile=event.policy_profile,
        metadata=event.metadata_json or {},
        rules=rules,
    )

    # Idempotent violation persistence (unique on event_id + rule_id)
    existing_rule_ids = set(
        (
            await session.execute(
                select(ViolationRecord.rule_id).where(ViolationRecord.event_id == event.event_id)
            )
        )
        .scalars()
        .all()
    )

    new_findings_count = 0
    for f in findings:
        if f.rule_id in existing_rule_ids:
            continue
        if f.evaluation_status == "CONFIRMED" and not f.evidence.strip():
            raise ValueError(f"Invariant violation prevented: empty evidence for {f.rule_id}")
        session.add(
            ViolationRecord(
                violation_uid=f"vio_{uuid.uuid4().hex[:20]}",
                call_id=event.call_id,
                event_id=event.event_id,
                agent_id=event.agent_id,
                rule_id=f.rule_id,
                policy_profile=f.policy_profile,
                category=f.category,
                severity=f.severity,
                evaluation_status=f.evaluation_status,
                detection_method=f.detection_method,
                risk_score=f.risk_score,
                confidence=f.confidence,
                evidence=f.evidence,
                description=f.description,
                recommended_remediation=f.recommended_remediation,
                policy_reference=f.policy_reference,
                is_synthetic_demo=event.is_synthetic_demo,
            )
        )
        new_findings_count += 1

    await session.flush()

    # Recompute call-level aggregate risk & compliance deterministically from ALL unique violations on call
    all_call_violations = (
        (await session.execute(select(ViolationRecord).where(ViolationRecord.call_id == call.call_id)))
        .scalars()
        .all()
    )
    risk_items = [
        RiskItem(
            severity=v.severity,
            evaluation_status=v.evaluation_status,
            risk_score=v.risk_score,
        )
        for v in all_call_violations
    ]
    summary = aggregate_call_risk(risk_items)

    # Monotonic critical protection (Invariant 4: critical violations cannot silently disappear)
    has_crit = call.has_critical_violation or summary.has_critical_violation
    has_high_or_crit_breach = has_crit or any(
        v.evaluation_status == "CONFIRMED" and v.severity in {"HIGH", "CRITICAL"}
        for v in all_call_violations
    )

    # Atomic optimistic lock update on CallRecord (retry up to 3 times if concurrent ingestion bumped version)
    prev_status = call.status
    next_status = prev_status
    for _attempt in range(3):
        await session.refresh(call)
        prev_status = call.status
        has_crit = call.has_critical_violation or summary.has_critical_violation
        next_status = compute_next_call_state(
            current_status=prev_status,
            event_type=event.event_type,
            has_critical_or_high_breach=has_high_or_crit_breach,
            out_of_order=event.out_of_order,
        )
        actual_event_count = (
            await session.execute(select(func.count(EventRecord.event_id)).where(EventRecord.call_id == call.call_id))
        ).scalar_one()

        now = utcnow()
        call_update = (
            update(CallRecord)
            .where(CallRecord.call_id == call.call_id, CallRecord.version == call.version)
            .values(
                status=next_status,
                compliance_status="CRITICAL_BREACH" if has_crit else summary.compliance_status,
                risk_score=summary.risk_score,
                risk_level="CRITICAL" if has_crit else summary.risk_level,
                has_critical_violation=has_crit,
                event_count=int(actual_event_count),
                violation_count=len(all_call_violations),
                ended_at=now if next_status in {"COMPLETED", "TERMINATED"} and call.ended_at is None else call.ended_at,
                version=call.version + 1,
                updated_at=now,
            )
        )
        upd_res = await session.execute(call_update)
        if upd_res.rowcount == 1:
            break
    else:
        raise RuntimeError(f"Optimistic concurrency conflict updating CallRecord {call.call_id}")

    if next_status != prev_status:
        session.add(
            CallStateTransitionRecord(
                call_id=call.call_id,
                event_id=event.event_id,
                from_status=prev_status,
                to_status=next_status,
                reason=f"Processed {event.event_type} (violations={len(all_call_violations)}, out_of_order={event.out_of_order})",
            )
        )

    elapsed_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000.0, 3)
    event.processing_status = "COMPLETED"
    event.processed_at = now
    event.rules_evaluated_count = len(rules)
    event.processing_latency_ms = elapsed_ms
    event.outcome_summary = (
        f"Evaluated {len(rules)} rules in {elapsed_ms}ms; "
        f"findings={len(findings)} (new={new_findings_count}); call_status={next_status}"
    )

    job.status = "COMPLETED"
    job.locked_by = None
    job.locked_until = None
    job.last_error = None
    job.updated_at = now

    session.add(
        AuditLogRecord(
            audit_uid=f"aud_{uuid.uuid4().hex[:20]}",
            call_id=event.call_id,
            event_id=event.event_id,
            action="EVENT_PROCESSED",
            actor=f"worker:{worker_id}",
            details_json={
                "rules_evaluated": len(rules),
                "findings_detected": len(findings),
                "new_findings_persisted": new_findings_count,
                "call_status": next_status,
                "risk_score": summary.risk_score,
                "latency_ms": elapsed_ms,
                "out_of_order": event.out_of_order,
            },
        )
    )
    await session.flush()
    return {
        "event_id": event.event_id,
        "call_id": event.call_id,
        "findings": len(findings),
        "new_findings": new_findings_count,
        "latency_ms": elapsed_ms,
    }


async def handle_job_failure(job_id: int, event_id: str, call_id: str, exc: Exception, worker_id: str) -> None:
    """Persist retry backoff or move job to DEAD_LETTER without marking event COMPLETED."""
    settings = get_settings()
    factory = get_session_factory()

    async def _persist() -> None:
        async with factory() as session:
            async with session.begin():
                job = await session.get(ProcessingJobRecord, job_id)
                event = await session.get(EventRecord, event_id)
                if job is None or event is None:
                    return
                now = utcnow()
                err_msg = f"{type(exc).__name__}: {str(exc)}"[:500]
                job.locked_by = None
                job.locked_until = None
                job.last_error = err_msg
                job.updated_at = now

                if job.attempts < job.max_attempts:
                    delay = min(
                        settings.job_max_backoff_seconds,
                        settings.job_base_backoff_seconds * (2 ** max(0, job.attempts - 1)),
                    ) + random.uniform(0.0, 0.1)
                    job.status = "PENDING"
                    job.available_at = now + timedelta(seconds=delay)
                    event.processing_status = "FAILED"
                    event.outcome_summary = f"Attempt {job.attempts}/{job.max_attempts} failed; retrying in {delay:.2f}s: {err_msg}"
                    action = "EVENT_RETRY_SCHEDULED"
                else:
                    job.status = "DEAD_LETTER"
                    event.processing_status = "DEAD_LETTER"
                    event.outcome_summary = f"Moved to DEAD_LETTER after {job.attempts} attempts: {err_msg}"
                    action = "EVENT_DEAD_LETTERED"

                session.add(
                    AuditLogRecord(
                        audit_uid=f"aud_{uuid.uuid4().hex[:20]}",
                        call_id=call_id,
                        event_id=event_id,
                        action=action,
                        actor=f"worker:{worker_id}",
                        details_json={
                            "attempts": job.attempts,
                            "max_attempts": job.max_attempts,
                            "error": err_msg,
                        },
                    )
                )

    if is_sqlite_backend():
        async with get_sqlite_lock():
            await _persist()
    else:
        await _persist()


async def run_worker_once(worker_id: str = "inline") -> bool:
    """Claim and process a single available job. Returns True if a job was processed."""
    factory = get_session_factory()
    job_id: Optional[int] = None
    event_id: str = ""
    call_id: str = ""

    async def _claim() -> bool:
        nonlocal job_id, event_id, call_id
        async with factory() as session:
            async with session.begin():
                await recover_expired_locks(session)
                job = await claim_next_job(session, worker_id)
                if job is None:
                    return False
                job_id = job.id
                event_id = job.event_id
                call_id = job.call_id
                return True

    if is_sqlite_backend():
        async with get_sqlite_lock():
            claimed = await _claim()
    else:
        claimed = await _claim()
    if not claimed:
        return False

    # Execute processing in its own ACID transaction
    async def _execute() -> bool:
        async with factory() as session:
            async with session.begin():
                job = await session.get(ProcessingJobRecord, job_id)
                if job is None or job.status != "PROCESSING":
                    return False
                await process_single_job(session, job, worker_id)
        return True

    try:
        if is_sqlite_backend():
            async with get_sqlite_lock():
                return await _execute()
        return await _execute()
    except Exception as exc:
        logger.warning("Job processing error", extra={"job_id": job_id, "error": str(exc)})
        await handle_job_failure(job_id, event_id, call_id, exc, worker_id)
        return True


async def drain_pending_jobs(max_iterations: int = 5000, worker_id: str = "drain") -> int:
    """Process all immediately available PENDING jobs (used in tests, benchmarks, and seeding)."""
    processed = 0
    for _ in range(max_iterations):
        did_work = await run_worker_once(worker_id=worker_id)
        if not did_work:
            break
        processed += 1
    return processed


async def reprocess_event(session: AsyncSession, event_id: str, actor: str) -> ProcessingJobRecord:
    """Queue an event for idempotent reprocessing."""
    job = (
        await session.execute(select(ProcessingJobRecord).where(ProcessingJobRecord.event_id == event_id))
    ).scalar_one_or_none()
    event = await session.get(EventRecord, event_id)
    if job is None or event is None:
        raise LookupError(f"Event '{event_id}' not found")

    now = utcnow()
    job.status = "PENDING"
    job.attempts = 0
    job.available_at = now
    job.locked_by = None
    job.locked_until = None
    job.last_error = None
    job.reprocess_count += 1
    job.updated_at = now

    event.processing_status = "PENDING"
    session.add(
        AuditLogRecord(
            audit_uid=f"aud_{uuid.uuid4().hex[:20]}",
            call_id=event.call_id,
            event_id=event.event_id,
            action="EVENT_REPROCESS_QUEUED",
            actor=actor,
            details_json={"reprocess_count": job.reprocess_count},
        )
    )
    await session.flush()
    return job


class WorkerPool:
    """Managed pool of async background worker tasks with graceful shutdown."""

    def __init__(self, concurrency: int = 4) -> None:
        self.concurrency = concurrency
        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._in_flight = 0
        self.started_at: Optional[datetime] = None

    @property
    def is_running(self) -> bool:
        return any(not t.done() for t in self._tasks)

    @property
    def active_workers(self) -> int:
        return sum(1 for t in self._tasks if not t.done())

    @property
    def in_flight_jobs(self) -> int:
        return self._in_flight

    async def start(self) -> None:
        if self._tasks:
            return
        self._stop_event.clear()
        self.started_at = utcnow()
        pid = os.getpid()
        for idx in range(self.concurrency):
            wid = f"p{pid}-w{idx}-{uuid.uuid4().hex[:6]}"
            self._tasks.append(asyncio.create_task(self._worker_loop(wid), name=f"callsentry-worker-{idx}"))
        logger.info("WorkerPool started with %d workers", self.concurrency)

    async def stop(self, timeout: float = 15.0) -> None:
        self._stop_event.set()
        get_wakeup_event().set()
        if not self._tasks:
            return
        done, pending = await asyncio.wait(self._tasks, timeout=timeout)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()
        logger.info("WorkerPool stopped gracefully")

    async def _worker_loop(self, worker_id: str) -> None:
        settings = get_settings()
        poll_sec = settings.queue_poll_interval_ms / 1000.0
        wakeup = get_wakeup_event()

        while not self._stop_event.is_set():
            did_work = False
            try:
                self._in_flight += 1
                did_work = await run_worker_once(worker_id=worker_id)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Unexpected error in worker %s: %s", worker_id, exc)
            finally:
                self._in_flight = max(0, self._in_flight - 1)

            if not did_work:
                wakeup.clear()
                try:
                    await asyncio.wait_for(wakeup.wait(), timeout=poll_sec)
                except asyncio.TimeoutError:
                    pass
