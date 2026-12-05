"""Executable automated tests proving all 10 mandatory CallSentry system invariants."""

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from callsentry.db.engine import get_session_factory
from callsentry.db.models import CallRecord, ProcessingJobRecord, ViolationRecord
from callsentry.invariants.verifier import verify_all_invariants
from callsentry.pipeline.state_machine import InvalidStateTransitionError, validate_transition
from callsentry.pipeline.worker import drain_pending_jobs, reprocess_event
from tests.conftest import ADMIN_HEADERS, INGEST_HEADERS


@pytest.mark.asyncio
async def test_all_ten_mandatory_invariants(client: AsyncClient):
    now = datetime.now(timezone.utc).isoformat()

    # 1. Ingest clean + critical + duplicate events + policy update
    e_clean = {
        "event_id": "inv-e1",
        "call_id": "inv-call-1",
        "agent_id": "agent-inv",
        "session_id": "sess-inv",
        "timestamp": now,
        "speaker": "AGENT",
        "event_type": "CALL_STARTED",
        "transcript": "Welcome to support.",
        "policy_profile": "financial_services",
        "sequence_no": 1,
    }
    e_crit = {
        "event_id": "inv-e2",
        "call_id": "inv-call-1",
        "agent_id": "agent-inv",
        "session_id": "sess-inv",
        "timestamp": now,
        "speaker": "AGENT",
        "event_type": "UTTERANCE",
        "transcript": "Please share your 6-digit OTP immediately.",
        "policy_profile": "financial_services",
        "sequence_no": 2,
    }
    e_followup = {
        "event_id": "inv-e3",
        "call_id": "inv-call-1",
        "agent_id": "agent-inv",
        "session_id": "sess-inv",
        "timestamp": now,
        "speaker": "SYSTEM",
        "event_type": "CALL_ENDED",
        "transcript": "Call ended normally.",
        "policy_profile": "financial_services",
        "sequence_no": 3,
    }
    # Event configured to permanently fail -> tests INV-07 (failed not marked successful)
    e_fail = {
        "event_id": "inv-e-fail",
        "call_id": "inv-call-fail",
        "agent_id": "agent-inv",
        "session_id": "sess-inv-fail",
        "timestamp": now,
        "speaker": "AGENT",
        "event_type": "UTTERANCE",
        "transcript": "Normal line",
        "policy_profile": "general_ai",
        "sequence_no": 1,
        "metadata": {"_simulate_worker_failure": True, "_fail_until_attempt": 99},
    }

    for ev in (e_clean, e_crit, e_crit, e_followup, e_fail):  # e_crit submitted twice (INV-02)
        r = await client.post("/api/v1/events", json=ev, headers=INGEST_HEADERS)
        assert r.status_code == 202

    # Drain until e_fail exhausts retries and reaches DEAD_LETTER
    for _ in range(12):
        await drain_pending_jobs()
        import asyncio
        await asyncio.sleep(0.05)

    # Policy change (INV-10)
    await client.patch(
        "/api/v1/policies/CS-GEN-001",
        json={"enabled": False, "reason": "Invariant test toggle"},
        headers=ADMIN_HEADERS,
    )

    # Idempotent reprocess of e_crit (INV-08)
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await reprocess_event(session, "inv-e2", actor="test:invariant")
    await drain_pending_jobs()

    # INV-04 verification: follow-up clean CALL_ENDED must NOT clear critical violation
    audit = (await client.get("/api/v1/calls/inv-call-1/audit", headers=ADMIN_HEADERS)).json()
    assert audit["call"]["has_critical_violation"] is True
    assert audit["call"]["compliance_status"] == "CRITICAL_BREACH"
    assert audit["call"]["status"] == "ESCALATED"

    # INV-07 verification: failed job is DEAD_LETTER and NOT COMPLETED
    fail_ev = (await client.get("/api/v1/events/inv-e-fail", headers=ADMIN_HEADERS)).json()
    assert fail_ev["processing_status"] == "DEAD_LETTER"
    assert fail_ev["job"]["status"] == "DEAD_LETTER"

    # Execute live invariant verifier endpoint (INV-01..INV-10)
    verify_resp = await client.get("/api/v1/invariants/verify", headers=ADMIN_HEADERS)
    assert verify_resp.status_code == 200
    data = verify_resp.json()
    assert data["all_passed"] is True, f"Failed invariants: {data}"
    assert data["passed_count"] == 10


@pytest.mark.asyncio
async def test_db_constraint_rejects_confirmed_violation_without_evidence(test_env):
    """Prove INV-03 is enforced at the database constraint layer as well."""
    factory = get_session_factory()
    async with factory() as session:
        call = CallRecord(call_id="c-db-1", agent_id="a1", session_id="s1")
        session.add(call)
        await session.flush()
        from callsentry.db.models import EventRecord

        ev = EventRecord(
            event_id="e-db-1",
            payload_hash="h1",
            call_id="c-db-1",
            agent_id="a1",
            session_id="s1",
            event_timestamp=datetime.now(timezone.utc),
            speaker="AGENT",
            event_type="UTTERANCE",
            transcript_masked="test",
            transcript_hash="th1",
        )
        session.add(ev)
        await session.flush()

        bad_vio = ViolationRecord(
            violation_uid="vio-bad-1",
            call_id="c-db-1",
            event_id="e-db-1",
            agent_id="a1",
            rule_id="CS-AUTH-001",
            policy_profile="general_ai",
            category="OTP_PASSWORD_SOLICITATION",
            severity="CRITICAL",
            evaluation_status="CONFIRMED",
            detection_method="DETERMINISTIC_REGEX",
            risk_score=90.0,
            confidence=0.99,
            evidence="   ",  # Empty whitespace violates INV-03 DB check constraint
            description="desc",
            recommended_remediation="rem",
            policy_reference="ref",
        )
        session.add(bad_vio)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()


def test_fsm_rejects_illegal_state_regression():
    """Prove INV-05 rejects illegal call lifecycle regressions."""
    with pytest.raises(InvalidStateTransitionError):
        validate_transition("COMPLETED", "ACTIVE")
    with pytest.raises(InvalidStateTransitionError):
        validate_transition("TERMINATED", "INITIATED")
    with pytest.raises(InvalidStateTransitionError):
        validate_transition("ESCALATED", "ACTIVE")
