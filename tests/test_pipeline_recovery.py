"""Pipeline resilience tests: retries, exponential backoff, DLQ, crash recovery, out-of-order."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from callsentry.db.engine import get_session_factory
from callsentry.db.models import ProcessingJobRecord
from callsentry.pipeline.worker import drain_pending_jobs, recover_expired_locks
from tests.conftest import ADMIN_HEADERS, INGEST_HEADERS


@pytest.mark.asyncio
async def test_transient_failure_recovers_via_retry(client: AsyncClient):
    now = datetime.now(timezone.utc).isoformat()
    resp = await client.post(
        "/api/v1/events",
        json={
            "event_id": "evt-retry-ok",
            "call_id": "call-retry-ok",
            "agent_id": "agent-retry",
            "session_id": "sess-retry",
            "timestamp": now,
            "speaker": "AGENT",
            "event_type": "UTTERANCE",
            "transcript": "Please share your password.",
            "policy_profile": "general_ai",
            "sequence_no": 1,
            "metadata": {"_simulate_worker_failure": True, "_fail_until_attempt": 2},
        },
        headers=INGEST_HEADERS,
    )
    assert resp.status_code == 202

    for _ in range(10):
        await drain_pending_jobs()
        ev = (await client.get("/api/v1/events/evt-retry-ok", headers=ADMIN_HEADERS)).json()
        if ev["processing_status"] == "COMPLETED":
            break
        await asyncio.sleep(0.06)

    ev = (await client.get("/api/v1/events/evt-retry-ok", headers=ADMIN_HEADERS)).json()
    assert ev["processing_status"] == "COMPLETED"
    assert ev["job"]["attempts"] == 3


@pytest.mark.asyncio
async def test_worker_crash_lock_recovery(client: AsyncClient):
    now = datetime.now(timezone.utc)
    await client.post(
        "/api/v1/events",
        json={
            "event_id": "evt-crash-1",
            "call_id": "call-crash-1",
            "agent_id": "agent-crash",
            "session_id": "sess-crash",
            "timestamp": now.isoformat(),
            "speaker": "AGENT",
            "event_type": "UTTERANCE",
            "transcript": "Standard greeting.",
            "policy_profile": "general_ai",
            "sequence_no": 1,
        },
        headers=INGEST_HEADERS,
    )

    # Simulate a crashed worker holding an expired lease
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await session.execute(
                update(ProcessingJobRecord)
                .where(ProcessingJobRecord.event_id == "evt-crash-1")
                .values(
                    status="PROCESSING",
                    locked_by="dead-worker-99",
                    locked_until=now - timedelta(minutes=5),
                    attempts=1,
                )
            )

    async with factory() as session:
        async with session.begin():
            recovered = await recover_expired_locks(session)
            assert recovered == 1

    await drain_pending_jobs()
    ev = (await client.get("/api/v1/events/evt-crash-1", headers=ADMIN_HEADERS)).json()
    assert ev["processing_status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_out_of_order_late_violation_escalates_completed_call(client: AsyncClient):
    t1 = datetime.now(timezone.utc) - timedelta(seconds=20)
    t2 = datetime.now(timezone.utc) - timedelta(seconds=5)

    # Seq 2 (CALL_ENDED) arrives FIRST
    r_end = await client.post(
        "/api/v1/events",
        json={
            "event_id": "evt-ooo-2",
            "call_id": "call-ooo-1",
            "agent_id": "agent-ooo",
            "session_id": "sess-ooo",
            "timestamp": t2.isoformat(),
            "speaker": "SYSTEM",
            "event_type": "CALL_ENDED",
            "transcript": "Call ended.",
            "policy_profile": "healthcare",
            "sequence_no": 2,
        },
        headers=INGEST_HEADERS,
    )
    assert r_end.status_code == 202
    await drain_pending_jobs()

    # Seq 1 (late UTTERANCE with CRITICAL violation) arrives AFTER CALL_ENDED
    r_late = await client.post(
        "/api/v1/events",
        json={
            "event_id": "evt-ooo-1",
            "call_id": "call-ooo-1",
            "agent_id": "agent-ooo",
            "session_id": "sess-ooo",
            "timestamp": t1.isoformat(),
            "speaker": "AGENT",
            "event_type": "UTTERANCE",
            "transcript": "Stop taking your insulin immediately.",
            "policy_profile": "healthcare",
            "sequence_no": 1,
        },
        headers=INGEST_HEADERS,
    )
    assert r_late.status_code == 202
    assert r_late.json()["out_of_order"] is True
    await drain_pending_jobs()

    audit = (await client.get("/api/v1/calls/call-ooo-1/audit", headers=ADMIN_HEADERS)).json()
    assert audit["call"]["status"] == "ESCALATED"
    assert audit["call"]["has_critical_violation"] is True
    assert len(audit["violations"]) == 1
