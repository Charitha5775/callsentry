"""Transactional event ingestion service with idempotency and duplicate detection."""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.config import get_settings
from callsentry.db.models import (
    AuditLogRecord,
    CallRecord,
    EventRecord,
    ProcessingJobRecord,
)
from callsentry.ingestion.normalizer import NormalizedEvent, normalize_event
from callsentry.ingestion.schemas import IngestEventRequest, IngestEventResponse
from callsentry.security.pii_masker import encrypt_transcript


class IdempotencyConflictError(ValueError):
    """Raised when the same event_id or idempotency_key is reused with a different payload."""


# Global lightweight wakeup signal for embedded workers
_wakeup_event: Optional[asyncio.Event] = None


def get_wakeup_event() -> asyncio.Event:
    global _wakeup_event
    if _wakeup_event is None:
        _wakeup_event = asyncio.Event()
    return _wakeup_event


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def notify_workers() -> None:
    if _wakeup_event is not None:
        _wakeup_event.set()


async def ingest_event(
    session: AsyncSession,
    req: IngestEventRequest,
    trace_id: str,
    actor: str,
) -> IngestEventResponse:
    """Validate, normalize, deduplicate, and durably enqueue an event in one ACID transaction."""
    settings = get_settings()
    norm: NormalizedEvent = normalize_event(req)

    # 1. Check duplicate by event_id or idempotency_key
    existing = await session.get(EventRecord, norm.event_id)
    if existing is None and norm.idempotency_key:
        existing = (
            await session.execute(
                select(EventRecord).where(EventRecord.idempotency_key == norm.idempotency_key)
            )
        ).scalar_one_or_none()

    if existing is not None:
        if existing.payload_hash != norm.payload_hash:
            raise IdempotencyConflictError(
                f"Idempotency conflict: identifier already exists with different payload hash"
            )
        return IngestEventResponse(
            status="duplicate_ignored",
            event_id=existing.event_id,
            call_id=existing.call_id,
            job_status=existing.processing_status,
            trace_id=trace_id,
            out_of_order=existing.out_of_order,
            message="Duplicate event detected via idempotency check; existing record preserved.",
        )

    # 2. Upsert CallRecord (with concurrent new-call race protection)
    call = await session.get(CallRecord, norm.call_id)
    out_of_order = False
    if call is None:
        try:
            async with session.begin_nested():
                call = CallRecord(
                    call_id=norm.call_id,
                    agent_id=norm.agent_id,
                    session_id=norm.session_id,
                    policy_profile=norm.policy_profile,
                    status="INITIATED",
                    compliance_status="COMPLIANT",
                    risk_score=0.0,
                    risk_level="LOW",
                    has_critical_violation=False,
                    event_count=0,
                    violation_count=0,
                    is_synthetic_demo=norm.is_synthetic_demo,
                    version=1,
                    started_at=norm.event_timestamp,
                    last_event_at=norm.event_timestamp,
                    metadata_json=dict(norm.metadata),
                )
                session.add(call)
                await session.flush()
        except IntegrityError:
            call = await session.get(CallRecord, norm.call_id)
            assert call is not None

    # Detect out-of-order by timestamp or sequence_no
    max_seq = (
        await session.execute(
            select(func.coalesce(func.max(EventRecord.sequence_no), 0)).where(
                EventRecord.call_id == norm.call_id
            )
        )
    ).scalar_one()
    if norm.event_timestamp < _as_utc(call.last_event_at) or (
        norm.sequence_no > 0 and norm.sequence_no < int(max_seq)
    ):
        out_of_order = True

    # 3. Insert EventRecord (masked transcript only at rest)
    event_rec = EventRecord(
        event_id=norm.event_id,
        idempotency_key=norm.idempotency_key,
        payload_hash=norm.payload_hash,
        call_id=norm.call_id,
        agent_id=norm.agent_id,
        session_id=norm.session_id,
        sequence_no=norm.sequence_no,
        event_timestamp=norm.event_timestamp,
        speaker=norm.speaker,
        event_type=norm.event_type,
        transcript_masked=norm.transcript_masked,
        transcript_hash=norm.transcript_hash,
        policy_profile=norm.policy_profile,
        metadata_json=norm.metadata,
        processing_status="PENDING",
        out_of_order=out_of_order,
        is_synthetic_demo=norm.is_synthetic_demo,
        trace_id=trace_id,
    )

    # 4. Insert durable ProcessingJobRecord with encrypted normalized transcript
    encrypted_payload = encrypt_transcript(norm.transcript_normalized, settings.jwt_secret)
    job_rec = ProcessingJobRecord(
        event_id=norm.event_id,
        call_id=norm.call_id,
        sequence_no=norm.sequence_no,
        event_timestamp=norm.event_timestamp,
        status="PENDING",
        attempts=0,
        max_attempts=settings.job_max_attempts,
        encrypted_transcript=encrypted_payload,
    )

    # 5. Insert AuditLogRecord anchoring ingestion
    audit_rec = AuditLogRecord(
        audit_uid=f"aud_{uuid.uuid4().hex[:20]}",
        call_id=norm.call_id,
        event_id=norm.event_id,
        action="EVENT_INGESTED",
        actor=actor,
        details_json={
            "event_type": norm.event_type,
            "speaker": norm.speaker,
            "policy_profile": norm.policy_profile,
            "out_of_order": out_of_order,
            "trace_id": trace_id,
        },
    )

    try:
        async with session.begin_nested():
            session.add(event_rec)
            await session.flush()
            session.add(job_rec)
            session.add(audit_rec)
            # Atomic SQL update avoids lost event_count increments under concurrent ingestion
            new_last = max(_as_utc(call.last_event_at), norm.event_timestamp)
            new_start = min(_as_utc(call.started_at), norm.event_timestamp)
            await session.execute(
                update(CallRecord)
                .where(CallRecord.call_id == norm.call_id)
                .values(
                    event_count=CallRecord.event_count + 1,
                    version=CallRecord.version + 1,
                    last_event_at=new_last,
                    started_at=new_start,
                )
            )
            await session.flush()
    except IntegrityError as exc:
        # Handle concurrent race condition where two identical requests arrived simultaneously
        race_existing = await session.get(EventRecord, norm.event_id)
        if race_existing is not None and race_existing.payload_hash == norm.payload_hash:
            return IngestEventResponse(
                status="duplicate_ignored",
                event_id=race_existing.event_id,
                call_id=race_existing.call_id,
                job_status=race_existing.processing_status,
                trace_id=trace_id,
                out_of_order=race_existing.out_of_order,
                message="Duplicate event resolved during concurrent ingestion.",
            )
        raise IdempotencyConflictError("Concurrent duplicate/conflict on event ingestion") from exc

    return IngestEventResponse(
        status="accepted",
        event_id=norm.event_id,
        call_id=norm.call_id,
        job_status="PENDING",
        trace_id=trace_id,
        out_of_order=out_of_order,
        message="Event accepted and queued for asynchronous compliance verification.",
    )
