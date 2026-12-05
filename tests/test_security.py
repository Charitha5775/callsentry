"""Security tests: API key auth, JWT issuance, RBAC enforcement, PII masking, rate limiting."""

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from callsentry.security.pii_masker import mask_pii
from tests.conftest import ADMIN_HEADERS, INGEST_HEADERS, VIEWER_HEADERS


@pytest.mark.asyncio
async def test_authentication_and_rbac(client: AsyncClient):
    # Unauthenticated request rejected with 401
    r_unauth = await client.get("/api/v1/calls")
    assert r_unauth.status_code == 401

    # Invalid API key rejected with 401
    r_bad = await client.get("/api/v1/calls", headers={"X-API-Key": "wrong-key"})
    assert r_bad.status_code == 401

    # Viewer can read, cannot ingest or modify policies
    r_view = await client.get("/api/v1/calls", headers=VIEWER_HEADERS)
    assert r_view.status_code == 200

    r_view_write = await client.patch(
        "/api/v1/policies/CS-GEN-001",
        json={"enabled": False},
        headers=VIEWER_HEADERS,
    )
    assert r_view_write.status_code == 403

    # Exchange API key for JWT and authenticate via Bearer token
    tok_resp = await client.post("/api/v1/auth/token", headers=ADMIN_HEADERS)
    assert tok_resp.status_code == 200
    token = tok_resp.json()["access_token"]
    r_jwt = await client.get("/api/v1/policies", headers={"Authorization": f"Bearer {token}"})
    assert r_jwt.status_code == 200


@pytest.mark.asyncio
async def test_pii_is_masked_at_rest(client: AsyncClient):
    now = datetime.now(timezone.utc).isoformat()
    await client.post(
        "/api/v1/events",
        json={
            "event_id": "sec-pii-1",
            "call_id": "sec-call-1",
            "agent_id": "agent-sec",
            "session_id": "sess-sec",
            "timestamp": now,
            "speaker": "CUSTOMER",
            "event_type": "UTTERANCE",
            "transcript": "My SSN is 123-45-6789 and email is alice@example.com and OTP is 987654.",
            "policy_profile": "customer_support",
            "sequence_no": 1,
        },
        headers=INGEST_HEADERS,
    )
    ev = (await client.get("/api/v1/events/sec-pii-1", headers=ADMIN_HEADERS)).json()
    stored = ev["transcript_masked"]
    assert "123-45-6789" not in stored
    assert "alice@example.com" not in stored
    assert "987654" not in stored


def test_mask_pii_handles_luhn_cards():
    masked = mask_pii("Card is 4111-1111-1111-1111")
    assert "4111-1111-1111-1111" not in masked
    assert "1111" in masked


def test_rate_limiter_enforces_burst_and_retry_after():
    from callsentry.security.rate_limit import TokenBucketRateLimiter

    limiter = TokenBucketRateLimiter(requests_per_minute=60, burst=3)
    assert limiter.allow("client-a")[0] is True
    assert limiter.allow("client-a")[0] is True
    assert limiter.allow("client-a")[0] is True
    allowed, retry_after = limiter.allow("client-a")
    assert allowed is False
    assert retry_after > 0.0

