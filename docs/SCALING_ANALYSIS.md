# CallSentry Scalability & 10x Bottleneck Analysis

## 1. Official 100,000 Daily Calls Workload Model (Theoretical)

Assuming 100,000 daily calls with an average of 12 events per call (`CALL_STARTED`, ~10 `UTTERANCE`/`TOOL_CALL` turns, `CALL_ENDED`) and a 4x peak traffic burst factor:

- **Daily event volume:** `1,200,000` events/day
- **Average call rate:** `1.157` calls/sec (`13.889` events/sec)
- **Peak burst rate (4x):** `4.63` calls/sec (`55.556` events/sec)
- **Estimated storage (~1,400 bytes/event + audit overhead):** ~`1.60 GB/day` (~`571 GB/year` uncompressed)

## 2. Empirical Measurement vs. Theoretical Projection

See `benchmarks/results/latest_benchmark.md` for actual measured single-node SQLite WAL metrics (2,000 burst+batch events processed with 0.0% errors, 10/10 invariants passing, 17.55 ms P50 worker evaluation latency).

On a single-file SQLite WAL instance, serialized file-level write locking caps sustained worker commit throughput at ~`22.7 events/sec`. That exceeds the 1x daily average (`13.89 events/sec`), **saturates** during a 4x peak burst (`55.56 events/sec`), and becomes the primary bottleneck at 10x traffic (`1,000,000 calls/day`, `138.89 avg / 555.56 peak events/sec`).

## 3. Bottlenecks at 10x Traffic (1M Calls/Day) & Architectural Evolution

1. **Database Write Contention (`processing_jobs` polling & `calls` updates):**
   - *Bottleneck:* Table-level write locking in SQLite or high `UPDATE` churn on `processing_jobs` in a single primary PostgreSQL instance.
   - *Evolution:* Use PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` across partitioned job tables, or replace DB polling with a **call-ID-partitioned Kafka / NATS JetStream / Redis Streams** broker (consistent hash `hash(call_id) % num_partitions` preserves per-call ordering with zero DB polling overhead).
2. **Repeated Policy Rule Queries per Event:**
   - *Bottleneck:* Querying `policy_rules` per event adds unnecessary DB roundtrips.
   - *Evolution:* Cache compiled `ComplianceRule` regexes in-process with a short TTL (e.g., 5s) or invalidate via `LISTEN/NOTIFY` whenever `PolicyAuditHistoryRecord` is written.
3. **Audit Table Growth (~16 GB/day at 10x):**
   - *Bottleneck:* Unbounded index growth on `events`, `audit_logs`, and `violations` degrades B-tree insert latency.
   - *Evolution:* Range-partition `events`, `audit_logs`, and `violations` by `ingested_at` / `detected_at` (monthly or weekly partitions), and archive cold partitions past `AUDIT_RETENTION_DAYS` to Parquet/S3 object storage.
4. **Horizontal API & Worker Scaling:**
   - *Evolution:* Run stateless FastAPI pods behind an L7 load balancer (with Redis-backed shared token-bucket rate limiting) and autoscale `worker_runner` replicas on queue lag (`PENDING` depth).
