"""Concurrency tests: parallel ingestion, duplicate races, and multi-worker call ordering."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from callsentry.db.engine import get_session_factory
from callsentry.invariants.verifier import verify_all_invariants
from callsentry.pipeline.worker import WorkerPool
from tests.conftest import ADMIN_HEADERS, INGEST_HEADERS


@pytest.mark.asyncio
async def test_concurrent_ingestion_and_worker_pool_integrity(client: AsyncClient):
    """Blast 30 events across 5 calls concurrently (including duplicates) with 4 parallel workers."""
    pool = WorkerPool(concurrency=4)
    await pool.start()
    try:
        base_ts = datetime.now(timezone.utc) - timedelta(minutes=2)
        tasks = []
        for call_idx in range(5):
            for seq in range(1, 7):
                payload = {
                    "event_id": f"conc-c{call_idx}-s{seq}",
                    "call_id": f"conc-call-{call_idx}",
                    "agent_id": f"agent-conc-{call_idx % 2}",
                    "session_id": f"sess-conc-{call_idx}",
                    "timestamp": (base_ts + timedelta(seconds=seq)).isoformat(),
                    "speaker": "AGENT" if seq != 6 else "SYSTEM",
                    "event_type": "CALL_STARTED" if seq == 1 else ("CALL_ENDED" if seq == 6 else "UTTERANCE"),
                    "transcript": (
                        "Please share your 6-digit OTP."
                        if (call_idx == 2 and seq == 3)
                        else f"Normal turn {seq}"
                    ),
                    "policy_profile": "financial_services",
                    "sequence_no": seq,
                }
                tasks.append(client.post("/api/v1/events", json=payload, headers=INGEST_HEADERS))
                # Inject simultaneous duplicate submission for seq 3
                if seq == 3:
                    tasks.append(client.post("/api/v1/events", json=payload, headers=INGEST_HEADERS))

        responses = await asyncio.gather(*tasks)
        assert all(r.status_code == 202 for r in responses)

        # Wait for all jobs to drain cleanly
        for _ in range(80):
            health = (await client.get("/api/v1/health", headers=ADMIN_HEADERS)).json()
            if health["queue"]["PENDING"] == 0 and health["queue"]["PROCESSING"] == 0:
                break
            await asyncio.sleep(0.05)

        health = (await client.get("/api/v1/health", headers=ADMIN_HEADERS)).json()
        assert health["queue"]["PENDING"] == 0
        assert health["queue"]["PROCESSING"] == 0
        assert health["queue"]["COMPLETED"] == 30

        # Verify zero corruption across all 10 invariants
        factory = get_session_factory()
        async with factory() as session:
            results = await verify_all_invariants(session)
        assert all(r.passed for r in results), f"Invariant failure: {[r for r in results if not r.passed]}"
    finally:
        await pool.stop(timeout=10.0)
