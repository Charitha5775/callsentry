"""Event ingestion, batch ingestion, lookup, and idempotent reprocessing routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.api.deps import enforce_rate_limit, get_db_session, require_audit, require_ingest, require_read
from callsentry.db.models import EventRecord, ProcessingJobRecord
from callsentry.ingestion.normalizer import EventValidationError
from callsentry.ingestion.schemas import (
    BatchIngestRequest,
    BatchIngestResponse,
    IngestEventRequest,
    IngestEventResponse,
)
from callsentry.ingestion.service import IdempotencyConflictError, ingest_event, notify_workers
from callsentry.logging_setup import request_id_ctx
from callsentry.pipeline.worker import reprocess_event
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/events", tags=["events"])


@router.post("", response_model=IngestEventResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_single_event(
    payload: IngestEventRequest,
    request: Request,
    principal: Principal = Depends(require_ingest),
    session: AsyncSession = Depends(get_db_session),
) -> IngestEventResponse:
    enforce_rate_limit(request, principal, cost=1.0)
    trace_id = request_id_ctx.get()
    try:
        res = await ingest_event(session=session, req=payload, trace_id=trace_id, actor=principal.subject)
    except EventValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "IDEMPOTENCY_CONFLICT", "message": str(exc)},
        ) from exc

    if res.status == "accepted":
        notify_workers()
    return res


@router.post("/batch", response_model=BatchIngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_batch_events(
    payload: BatchIngestRequest,
    request: Request,
    principal: Principal = Depends(require_ingest),
    session: AsyncSession = Depends(get_db_session),
) -> BatchIngestResponse:
    enforce_rate_limit(request, principal, cost=float(len(payload.events)))
    trace_id = request_id_ctx.get()
    results = []
    accepted = 0
    duplicates = 0
    for item in payload.events:
        try:
            res = await ingest_event(session=session, req=item, trace_id=trace_id, actor=principal.subject)
        except EventValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": exc.code, "event_id": item.event_id, "message": exc.message},
            ) from exc
        except IdempotencyConflictError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "IDEMPOTENCY_CONFLICT", "event_id": item.event_id, "message": str(exc)},
            ) from exc
        results.append(res)
        if res.status == "accepted":
            accepted += 1
        else:
            duplicates += 1

    if accepted > 0:
        notify_workers()
    return BatchIngestResponse(accepted=accepted, duplicates=duplicates, results=results)


@router.get("/{event_id}")
async def get_event_status(
    event_id: str,
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"Event '{event_id}' not found")
    job = (
        await session.execute(select(ProcessingJobRecord).where(ProcessingJobRecord.event_id == event_id))
    ).scalar_one_or_none()
    return {
        "event_id": event.event_id,
        "call_id": event.call_id,
        "agent_id": event.agent_id,
        "speaker": event.speaker,
        "event_type": event.event_type,
        "transcript_masked": event.transcript_masked,
        "processing_status": event.processing_status,
        "out_of_order": event.out_of_order,
        "outcome_summary": event.outcome_summary,
        "processing_latency_ms": event.processing_latency_ms,
        "trace_id": event.trace_id,
        "job": {
            "status": job.status if job else None,
            "attempts": job.attempts if job else 0,
            "reprocess_count": job.reprocess_count if job else 0,
            "last_error": job.last_error if job else None,
        },
    }


@router.post("/{event_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def trigger_event_reprocess(
    event_id: str,
    principal: Principal = Depends(require_audit),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        job = await reprocess_event(session=session, event_id=event_id, actor=principal.subject)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    notify_workers()
    return {
        "status": "reprocess_queued",
        "event_id": event_id,
        "reprocess_count": job.reprocess_count,
    }
