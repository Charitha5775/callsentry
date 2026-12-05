# CallSentry Benchmark Report

**Generated:** `2026-12-05T18:59:15.290121+00:00`  
**Backend:** `sqlite+aiosqlite (WAL mode, single-node local run)` | **Workers:** `4`

## 1. Actual Measured Results (Empirical)

| Metric | Measured Value |
| --- | --- |
| Total Events Processed | 2000 |
| Single-Event Burst Throughput | 37.6 events/sec |
| Batch Ingestion Throughput (200/req) | 76.76 events/sec |
| Async Worker Processing Throughput | 22.49 events/sec |
| Ingestion Latency (P50 / P95 / P99) | 624.331 / 996.341 / 1038.221 ms |
| Worker Event Latency (P50 / P95 / P99) | 17.81 / 37.274 / 54.246 ms |
| Error Percentage | 0.0% |
| Memory RSS (Start -> End) | 87.75 MB -> 108.31 MB |
| Sampled CPU Usage | 8.2% |
| Post-Benchmark Invariants Passed | 10 / 10 |

## 2. Theoretical Capacity Projections (Analytical Estimates)

> **Note:** The table below contains analytical workload projections clearly separated from measured single-node results above.

| Parameter | 1x Target (100k calls/day) | 10x Stress (1M calls/day) |
| --- | --- | --- |
| Daily Calls | 100,000 | 1,000,000 |
| Assumed Events / Call | 12 | 12 |
| Daily Event Volume | 1,200,000 | 12,000,000 |
| Average Calls / Sec | 1.157 | 11.574 |
| Average Events / Sec | 13.889 | 138.889 |
| Peak Events / Sec (4x burst) | 55.556 | 555.556 |
| Daily Storage Estimate | 1602.17 MB | 16021.73 MB |
| Annual Storage Estimate | 571.09 GB | 5710.87 GB |
