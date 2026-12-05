"""Tests for event ingestion, schema validation, normalization, and idempotency."""

from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from tests.conftest import ADMIN_HEADERS, INGEST_HEADERS


@pytest.mark.asyncio
async def test_ingest_normalizes_aliases_and_unicode(client: AsyncClient):
    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "event_id": "evt-norm-001",
        "call_id": "call-norm-001",
        "agent_id": "agent-01",
        "session_id": "sess-01",
        "timestamp": now,
        "speaker": "assistant",
        "event_type": "transcript",
        "transcript": "Ｈｅｌｌｏ\u200b   world\x07!",
        "policy_profile": "customer_support",
        "sequence_no": 1,
    }
    resp = await client.post("/api/v1/events", json=payload, headers=INGEST_HEADERS)
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "accepted"
    assert "X-Request-ID" in resp.headers

    ev_resp = await client.get("/api/v1/events/evt-norm-001", headers=ADMIN_HEADERS)
    assert ev_resp.status_code == 200
    ev = ev_resp.json()
    assert ev["speaker"] == "AGENT"
    assert ev["event_type"] == "UTTERANCE"
    assert ev["transcript_masked"] == "Hello world!"


@pytest.mark.asyncio
async def test_idempotent_duplicate_and_conflict_detection(client: AsyncClient):
    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "event_id": "evt-dup-001",
        "idempotency_key": "idem-key-001",
        "call_id": "call-dup-001",
        "agent_id": "agent-01",
        "session_id": "sess-01",
        "timestamp": now,
        "speaker": "AGENT",
        "event_type": "UTTERANCE",
        "transcript": "Standard greeting.",
        "policy_profile": "general_ai",
        "sequence_no": 1,
    }
    r1 = await client.post("/api/v1/events", json=payload, headers=INGEST_HEADERS)
    assert r1.status_code == 202
    assert r1.json()["status"] == "accepted"

    # Exact duplicate -> duplicate_ignored
    r2 = await client.post("/api/v1/events", json=payload, headers=INGEST_HEADERS)
    assert r2.status_code == 202
    assert r2.json()["status"] == "duplicate_ignored"

    # Same event_id with altered transcript -> 409 Conflict
    altered = dict(payload, transcript="Altered payload!")
    r3 = await client.post("/api/v1/events", json=altered, headers=INGEST_HEADERS)
    assert r3.status_code == 409


@pytest.mark.asyncio
async def test_timestamp_skew_validation(client: AsyncClient):
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    resp = await client.post(
        "/api/v1/events",
        json={
            "event_id": "evt-future-001",
            "call_id": "call-future-001",
            "agent_id": "agent-01",
            "session_id": "sess-01",
            "timestamp": future,
            "speaker": "AGENT",
            "event_type": "UTTERANCE",
            "transcript": "Future event",
        },
        headers=INGEST_HEADERS,
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["detail"]["code"] == "TIMESTAMP_IN_FUTURE"
