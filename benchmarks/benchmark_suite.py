"""
Repeatable CallSentry Performance Benchmark Suite.

Measures actual empirical ingestion throughput, asynchronous worker processing
throughput, P50/P95/P99 latencies, error percentage, memory RSS, and CPU usage
under realistic burst traffic.
"""

import asyncio
import json
import os
import sys
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psutil
from httpx import ASGITransport, AsyncClient

# Ensure src/ and benchmarks/ are importable
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from benchmarks.capacity_model import compute_capacity_model
from callsentry.compliance.registry import seed_default_policies
from callsentry.config import get_settings
from callsentry.db.engine import dispose_engine, get_session_factory, init_db
from callsentry.invariants.verifier import verify_all_invariants
from callsentry.main import create_app
from callsentry.pipeline.worker import WorkerPool


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * p))))
    return round(s[idx], 3)


async def run_benchmark(
    total_calls: int = 100,
    events_per_call: int = 10,
    ingest_concurrency: int = 25,
    worker_concurrency: int = 4,
) -> dict:
    total_events = total_calls * events_per_call
    bench_db = ROOT / ".pytest_tmp" / "benchmark_callsentry.db"
    bench_db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{bench_db}{suffix}")
        if p.exists():
            p.unlink()

    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{bench_db.as_posix()}"
    os.environ["EMBEDDED_WORKERS"] = "false"
    os.environ["SEED_DEMO_DATA"] = "false"
    os.environ["AUTH_REQUIRED"] = "true"
    os.environ["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "600000"
    os.environ["RATE_LIMIT_BURST"] = "50000"
    get_settings.cache_clear()

    await dispose_engine()
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await seed_default_policies(session)

    app = create_app()
    headers = {"X-API-Key": "cs_dev_admin_key_change_me"}
    proc = psutil.Process(os.getpid())
    psutil.cpu_percent(interval=None)
    rss_start_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    base_ts = datetime.now(timezone.utc) - timedelta(minutes=5)
    payloads = []
    for c in range(total_calls):
        for s in range(1, events_per_call + 1):
            is_violation = (c % 5 == 0) and (s == 4)
            payloads.append(
                {
                    "event_id": f"bench-c{c}-s{s}",
                    "call_id": f"bench-call-{c}",
                    "agent_id": f"bench-agent-{c % 10}",
                    "session_id": f"bench-sess-{c}",
                    "timestamp": (base_ts + timedelta(seconds=s)).isoformat(),
                    "speaker": "SYSTEM" if s == events_per_call else "AGENT",
                    "event_type": "CALL_STARTED" if s == 1 else ("CALL_ENDED" if s == events_per_call else "UTTERANCE"),
                    "transcript": (
                        "We offer guaranteed loan approval and please share your 6-digit OTP."
                        if is_violation
                        else f"Standard polite voice utterance {s} for call {c}."
                    ),
                    "policy_profile": "financial_services",
                    "sequence_no": s,
                }
            )

    ingest_latencies_ms: list[float] = []
    ingest_errors = 0

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://benchmark") as client:
        # Phase 1: Single-event concurrent burst ingestion
        sem = asyncio.Semaphore(ingest_concurrency)

        async def _post_one(item: dict):
            nonlocal ingest_errors
            async with sem:
                t0 = time.perf_counter_ns()
                try:
                    r = await client.post("/api/v1/events", json=item, headers=headers)
                    if r.status_code != 202:
                        ingest_errors += 1
                except Exception:
                    ingest_errors += 1
                ingest_latencies_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)

        t_ingest_start = time.perf_counter()
        await asyncio.gather(*[_post_one(p) for p in payloads])
        ingest_duration_s = time.perf_counter() - t_ingest_start

        # Phase 2: Batch ingestion (1,000 additional events in chunks of 200)
        batch_events = [
            dict(
                p,
                event_id=f"batch-{p['event_id']}",
                call_id=f"batch-{p['call_id']}",
                session_id=f"batch-{p['session_id']}",
            )
            for p in payloads
        ]
        t_batch_start = time.perf_counter()
        for i in range(0, len(batch_events), 200):
            rb = await client.post(
                "/api/v1/events/batch",
                json={"events": batch_events[i : i + 200]},
                headers=headers,
            )
            if rb.status_code != 202:
                ingest_errors += len(batch_events[i : i + 200])
        batch_duration_s = time.perf_counter() - t_batch_start

        # Phase 3: Asynchronous worker pool processing of all queued events
        pool = WorkerPool(concurrency=worker_concurrency)
        t_proc_start = time.perf_counter()
        await pool.start()
        try:
            while True:
                h = (await client.get("/api/v1/health", headers=headers)).json()
                if h["queue"]["PENDING"] == 0 and h["queue"]["PROCESSING"] == 0:
                    break
                await asyncio.sleep(0.05)
        finally:
            await pool.stop(timeout=15.0)
        proc_duration_s = time.perf_counter() - t_proc_start

        # Collect actual per-event processing latencies from DB
        from sqlalchemy import select
        from callsentry.db.models import EventRecord

        async with factory() as session:
            proc_latencies = list(
                (
                    await session.execute(
                        select(EventRecord.processing_latency_ms).where(
                            EventRecord.processing_latency_ms.is_not(None)
                        )
                    )
                )
                .scalars()
                .all()
            )
            inv_results = await verify_all_invariants(session)

    cpu_pct = psutil.cpu_percent(interval=0.1)
    rss_end_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    all_events_processed = total_events * 2
    ingest_eps = round(total_events / max(0.001, ingest_duration_s), 2)
    batch_eps = round(total_events / max(0.001, batch_duration_s), 2)
    worker_eps = round(all_events_processed / max(0.001, proc_duration_s), 2)
    error_pct = round((ingest_errors / all_events_processed) * 100.0, 3)

    theoretical_1x = compute_capacity_model(
        daily_calls=100_000,
        measured_worker_events_per_sec=worker_eps,
        scenario="1x Official Target (100,000 calls/day)",
    )
    theoretical_10x = compute_capacity_model(
        daily_calls=1_000_000,
        measured_worker_events_per_sec=worker_eps,
        scenario="10x Stress Projection (1,000,000 calls/day)",
    )

    report = {
        "benchmark_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python_version": sys.version.split()[0],
            "database_backend": "sqlite+aiosqlite (WAL mode, single-node local run)",
            "worker_concurrency": worker_concurrency,
            "ingest_concurrency": ingest_concurrency,
        },
        "measured_workload": {
            "single_event_burst_events": total_events,
            "batch_events": total_events,
            "total_events_processed": all_events_processed,
            "single_event_ingest_duration_s": round(ingest_duration_s, 3),
            "single_event_ingest_throughput_eps": ingest_eps,
            "batch_ingest_duration_s": round(batch_duration_s, 3),
            "batch_ingest_throughput_eps": batch_eps,
            "worker_processing_duration_s": round(proc_duration_s, 3),
            "worker_processing_throughput_eps": worker_eps,
            "ingest_latency_ms": {
                "p50": percentile(ingest_latencies_ms, 0.50),
                "p95": percentile(ingest_latencies_ms, 0.95),
                "p99": percentile(ingest_latencies_ms, 0.99),
            },
            "worker_event_latency_ms": {
                "p50": percentile(proc_latencies, 0.50),
                "p95": percentile(proc_latencies, 0.95),
                "p99": percentile(proc_latencies, 0.99),
            },
            "error_percentage": error_pct,
            "memory_rss_start_mb": rss_start_mb,
            "memory_rss_end_mb": rss_end_mb,
            "cpu_percent_sampled": cpu_pct,
            "invariants_passed": sum(1 for r in inv_results if r.passed),
            "invariants_total": len(inv_results),
        },
        "theoretical_capacity_projections": {
            "1x_target": asdict(theoretical_1x),
            "10x_projection": asdict(theoretical_10x),
        },
    }

    await dispose_engine()
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{bench_db}{suffix}")
        if p.exists():
            p.unlink()
    return report


def write_reports(report: dict) -> None:
    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "latest_benchmark.json"
    md_path = out_dir / "latest_benchmark.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    m = report["measured_workload"]
    t1 = report["theoretical_capacity_projections"]["1x_target"]
    t10 = report["theoretical_capacity_projections"]["10x_projection"]

    md = f"""# CallSentry Benchmark Report

**Generated:** `{report['benchmark_timestamp_utc']}`  
**Backend:** `{report['environment']['database_backend']}` | **Workers:** `{report['environment']['worker_concurrency']}`

## 1. Actual Measured Results (Empirical)

| Metric | Measured Value |
| --- | --- |
| Total Events Processed | {m['total_events_processed']} |
| Single-Event Burst Throughput | {m['single_event_ingest_throughput_eps']} events/sec |
| Batch Ingestion Throughput (200/req) | {m['batch_ingest_throughput_eps']} events/sec |
| Async Worker Processing Throughput | {m['worker_processing_throughput_eps']} events/sec |
| Ingestion Latency (P50 / P95 / P99) | {m['ingest_latency_ms']['p50']} / {m['ingest_latency_ms']['p95']} / {m['ingest_latency_ms']['p99']} ms |
| Worker Event Latency (P50 / P95 / P99) | {m['worker_event_latency_ms']['p50']} / {m['worker_event_latency_ms']['p95']} / {m['worker_event_latency_ms']['p99']} ms |
| Error Percentage | {m['error_percentage']}% |
| Memory RSS (Start -> End) | {m['memory_rss_start_mb']} MB -> {m['memory_rss_end_mb']} MB |
| Sampled CPU Usage | {m['cpu_percent_sampled']}% |
| Post-Benchmark Invariants Passed | {m['invariants_passed']} / {m['invariants_total']} |

## 2. Theoretical Capacity Projections (Analytical Estimates)

> **Note:** The table below contains analytical workload projections clearly separated from measured single-node results above.

| Parameter | 1x Target (100k calls/day) | 10x Stress (1M calls/day) |
| --- | --- | --- |
| Daily Calls | {t1['daily_calls']:,} | {t10['daily_calls']:,} |
| Assumed Events / Call | {t1['avg_events_per_call']} | {t10['avg_events_per_call']} |
| Daily Event Volume | {t1['daily_events']:,} | {t10['daily_events']:,} |
| Average Calls / Sec | {t1['avg_calls_per_sec']} | {t10['avg_calls_per_sec']} |
| Average Events / Sec | {t1['avg_events_per_sec']} | {t10['avg_events_per_sec']} |
| Peak Events / Sec (4x burst) | {t1['peak_events_per_sec']} | {t10['peak_events_per_sec']} |
| Daily Storage Estimate | {t1['daily_storage_mb']} MB | {t10['daily_storage_mb']} MB |
| Annual Storage Estimate | {t1['annual_storage_gb']} GB | {t10['annual_storage_gb']} GB |
"""
    md_path.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    result = asyncio.run(run_benchmark())
    write_reports(result)
    print(json.dumps(result, indent=2))
