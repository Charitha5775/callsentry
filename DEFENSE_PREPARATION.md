# CallSentry — Technical Defense & Architecture Guide

## Part I: System Deep-Dive

### 1. Project Introduction
CallSentry is an event-driven AI voice compliance monitoring and invariant verification platform engineered to continuously audit autonomous voice agents operating at 100,000+ daily calls across five regulated profiles: `financial_services`, `healthcare`, `customer_support`, `identity_verification`, and `general_ai`. Rather than trusting probabilistic LLM classifiers as the sole compliance gate, CallSentry combines deterministic enforcement, database-level invariants, call-ordered asynchronous workers, and full audit traceability.

### 2. Architecture Explanation
CallSentry uses a modular monolith with decoupled asynchronous background workers (`src/callsentry/`):
- **API Gateway & Ingestion (`callsentry.api`, `callsentry.ingestion`):** Authenticates callers via constant-time `X-API-Key` comparison or HS256 JWT (`callsentry.security.auth`), enforces RBAC (`admin`, `auditor`, `ingestor`, `viewer`), applies per-principal token-bucket rate limiting (`TokenBucketRateLimiter`), injects `X-Request-ID`, validates schemas/timestamps, normalizes Unicode/aliases, masks PII, and encrypts transient evaluation text.
- **Compliance & Risk (`callsentry.compliance`, `callsentry.risk`):** Loads enabled DB rules (`policy_rules`) for the call's profile, executes deterministic evaluators first (`DETERMINISTIC_LUHN_PII`, `DETERMINISTIC_METADATA_CHECK`, `DETERMINISTIC_REGEX`, `DETERMINISTIC_KEYWORD_CORRELATION`), optionally runs `SUPPLEMENTARY_SEMANTIC`, and aggregates call risk via `aggregate_call_risk`.
- **Async Pipeline & State Machine (`callsentry.pipeline`):** Claims jobs per-call in sequence/timestamp order (`claim_next_job`), tracks lifecycle transitions (`state_machine.py`), handles exponential backoff + jitter retries and Dead-Letter Queue (`DEAD_LETTER`), and reclaims expired worker leases (`recover_expired_locks`).
- **Audit, Analytics & Invariants (`callsentry.audit`, `callsentry.analytics`, `callsentry.invariants`):** Exposes call audit timelines, multi-filter queries, system telemetry, and live executable verification of all 10 mandatory invariants (`verify_all_invariants`).
- **Monitoring Dashboard (`src/dashboard/`):** React 18 + TypeScript SPA with 8 API-driven pages served by Nginx in Docker Compose or FastAPI static mount locally.

### 3. Event Lifecycle
1. Client submits `POST /api/v1/events` or `/batch`.
2. `normalize_event` validates timestamp skew (`max_timestamp_future_skew_seconds=300`, `max_timestamp_past_age_days=365`), maps speaker/event aliases, normalizes NFKC Unicode, strips zero-width/control characters, masks PII into `transcript_masked`, and computes deterministic `payload_hash` + `transcript_hash`.
3. `ingest_event` checks `event_id` and `idempotency_key`: identical `payload_hash` returns `202 duplicate_ignored`; differing hash returns `409 Conflict`.
4. Inside one ACID transaction, `ingest_event` upserts `CallRecord` (with atomic SQL `event_count + 1`), inserts `EventRecord` (`PENDING`), inserts `ProcessingJobRecord` (storing Fernet-encrypted `transcript_normalized`), and logs `EVENT_INGESTED` in `audit_logs`.
5. `WorkerPool` claims the earliest eligible job for a `call_id` not currently `PROCESSING`, decrypts the transcript in memory, evaluates rules, inserts unique `(event_id, rule_id)` `ViolationRecord`s, recomputes `CallRecord` risk/status with optimistic `version` check, records `CallStateTransitionRecord`, and marks `EventRecord` + `ProcessingJobRecord` as `COMPLETED`.

### 4. Rule Engine
Rules are stored in `policy_rules` (not hardcoded in `if/else` branches) and editable via `POST/PATCH /api/v1/policies`. Every rule includes `rule_id`, `policy_profile`, `category`, `severity`, `detection_method`, `patterns_json`, `keywords_json`, `speaker_scope`, `weight`, `recommended_remediation`, `policy_reference`, `enabled`, and `version`. Negative-disclaimer context checking (`_has_negation_context`) prevents educational advisories (e.g., *"we will never ask for your OTP"*) from triggering false positives, while `CRITICAL` enforcement never relies on `SUPPLEMENTARY_SEMANTIC`.

### 5. Risk Calculation
`aggregate_call_risk` applies `STATUS_MULTIPLIERS` (`CONFIRMED=1.0`, `SUSPECTED=0.6`, `INCONCLUSIVE=0.2`) to each violation's `risk_score`, then aggregates `min(100.0, max(effective) + 0.25 * sum(remaining effective))`. It explicitly documents that scores (`0–100`) are a deterministic triage index, not a statistically calibrated probability.

### 6. Invariant Verification
All 10 mandatory invariants (`INV-01`..`INV-10`) are enforced via DB constraints (`CHECK`, `UNIQUE`, `FOREIGN KEY`), FSM validation, transactional coupling, and live SQL checks via `GET /api/v1/invariants/verify`.

### 7. Concurrency Handling
- **Ingestion:** Nested savepoint handles concurrent first-event `CallRecord` insertion races (`IntegrityError` fallback), and atomic SQL `SET event_count = event_count + 1, version = version + 1` eliminates lost updates.
- **Workers:** `claim_next_job` uses a correlated `NOT EXISTS (... status = 'PROCESSING' AND call_id = ...)` predicate + atomic `UPDATE ... WHERE id = :id AND status = 'PENDING'`, ensuring at most one worker processes a given `call_id` at a time. `process_single_job` refreshes `CallRecord` and retries its optimistic `WHERE version = :v` update up to 3 times if concurrent ingestion bumped `version`.
- **SQLite vs PostgreSQL:** SQLite uses `asyncio.Lock` write serialization (`get_sqlite_lock()`) in local single-process runs to eliminate `SQLITE_BUSY` deferred-upgrade deadlocks, while PostgreSQL relies on native MVCC row locking.

### 8. Idempotency
- Ingestion deduplicates by `event_id` PK and `idempotency_key` UNIQUE index, comparing `payload_hash`.
- Violation persistence checks existing `(event_id, rule_id)` pairs backed by `uq_violation_event_rule`.
- Reprocessing (`POST /api/v1/events/{id}/reprocess`) increments `reprocess_count` without duplicating violations or inflating `CallRecord.risk_score`.

### 9. Database Design
Eight normalized tables: `calls`, `events`, `processing_jobs`, `violations`, `policy_rules`, `policy_audit_history`, `audit_logs`, and `call_state_transitions`, enforced by `CHECK` constraints (`ck_confirmed_violation_requires_evidence`, `ck_calls_valid_status`, `ck_events_completed_has_timestamp`), composite indexes (`ix_events_call_seq_ts`, `ix_jobs_poll`), and cascading foreign keys.

### 10. Queue Architecture
A relational durable queue (`processing_jobs`) stores `status`, `attempts`, `max_attempts`, `available_at`, `locked_by`, `locked_until`, and Fernet-encrypted `encrypted_transcript`, paired with an `asyncio.Event` wakeup signal for sub-millisecond in-process dispatch and polling fallback for cross-process workers (`worker_runner.py`).

### 11. 100,000-Call Scalability
At 12 events/call (`1.2M` events/day), average load is `1.157 calls/sec` (`13.89 events/sec`), peaking at `4.63 calls/sec` (`55.56 events/sec` at 4x burst), requiring ~`1.60 GB/day` storage.

### 12. Benchmark Methodology
`benchmarks/benchmark_suite.py` exercises real FastAPI ASGI HTTP ingestion (1,000 concurrent burst events + 1,000 batch events) followed by a 4-worker `WorkerPool` drain, measuring P50/P95/P99 latency, throughput, error %, RSS memory, CPU %, and post-run invariant checks.

### 13. Security
Constant-time API key verification (`hmac.compare_digest`), HS256 JWT issuance, RBAC permission gates, token-bucket rate limiting, PII masking before storage/logging, Fernet encryption for transient worker payloads, and safe structured JSON error responses.

### 14. Failure Recovery
Transient worker errors schedule exponential backoff + jitter (`PENDING`) and mark `events.processing_status = 'FAILED'` (never `COMPLETED`). Exhausting retries moves jobs to `DEAD_LETTER`. Crashed workers holding expired `locked_until` leases are reclaimed by `recover_expired_locks`. `WorkerPool.stop()` drains in-flight tasks gracefully.

### 15. 10x Scaling (1M Calls/Day)
At `555.56 peak events/sec` (~`16 GB/day`), bottlenecks shift to DB job-table polling, uncached rule queries, and single-table index growth. Mitigation: call-ID-partitioned Kafka/Redis Streams, in-memory rule caching with `LISTEN/NOTIFY` invalidation, time-partitioned audit tables with cold object-storage archival, and Redis-backed shared rate limiting.

### 16. Trade-Offs
1. Relational durable queue vs Kafka: simplifies 1x deployment and ensures ACID ingestion+enqueue, at the cost of polling overhead at 10x.
2. Deterministic rules + supplementary semantic vs LLM-only: guarantees sub-20ms predictable critical enforcement with low FP/FN, while requiring explicit rule authoring for novel paraphrased threats.
3. Fernet-encrypted payload on `processing_jobs` vs plaintext `events`: protects PII at rest while preserving idempotent reprocessability.

---

## Part II: 42 Technical Interview Questions & Detailed Answers

1. **Why use a modular monolith with an async worker runner instead of separate microservices?**
   Avoids distributed network hops, two-phase commits, and operational overhead while maintaining clean module boundaries (`ingestion`, `compliance`, `risk`, `pipeline`, `invariants`, `audit`, `analytics`) and independent worker scaling via `worker_runner.py`.
2. **How does CallSentry guarantee idempotency if a telephony gateway retries an event?**
   `ingest_event` checks `event_id` PK and `idempotency_key` UNIQUE index. Identical `payload_hash` returns `202 duplicate_ignored`; altered payload returns `409 Conflict`. Concurrent identical requests hit a savepoint `IntegrityError` and resolve cleanly to `duplicate_ignored`.
3. **Why encrypt `encrypted_transcript` on `processing_jobs` instead of storing raw text in `events`?**
   `events.transcript_masked` strips raw SSNs, cards, emails, phones, and OTPs so audit queries/logs never expose PII at rest, while workers still need the unmasked normalized text (encrypted with Fernet derived from `JWT_SECRET`) to run Luhn and regex checks accurately and support idempotent reprocessing.
4. **How do you prevent SQLite `database is locked` errors under concurrent bursts in local testing?**
   SQLite escalates `DEFERRED` read transactions to write locks and throws `SQLITE_BUSY` immediately on upgrade contention. `db/engine.py` uses a lightweight `asyncio.Lock` (`get_sqlite_lock()`) around SQLite write sessions (`POST/PUT/PATCH/DELETE` and worker claims/writes), while PostgreSQL skips it completely and uses MVCC row locking.
5. **How does `claim_next_job` enforce per-call ordering across multiple parallel workers?**
   The query checks `NOT EXISTS (SELECT 1 FROM processing_jobs p2 WHERE p2.call_id = processing_jobs.call_id AND p2.status = 'PROCESSING')`, orders by `(sequence_no ASC, event_timestamp ASC, id ASC)`, and claims atomically via `UPDATE ... WHERE id = :id AND status = 'PENDING'`.
6. **What happens if `CALL_ENDED` arrives before an earlier `UTTERANCE` containing a critical breach?**
   Ingestion flags `out_of_order = True` without dropping the event. When processed, the FSM (`compute_next_call_state`) allows `COMPLETED -> ESCALATED` on high/critical breaches (while forbidding `COMPLETED -> ACTIVE`), ensuring Invariant 4 and Invariant 5 both hold.
7. **How does CallSentry prove Invariant 3 (every confirmed violation has evidence) at both app and DB layers?**
   `process_single_job` rejects empty evidence before adding `ViolationRecord`, and `violations` defines `CheckConstraint("evaluation_status != 'CONFIRMED' OR length(trim(evidence)) > 0")`, proven by `test_db_constraint_rejects_confirmed_violation_without_evidence`.
8. **Why does `process_single_job` recompute `calls.risk_score` from all violations on the call instead of adding delta scores?**
   Delta addition breaks idempotency during retries or reprocessing. Recomputing deterministically from the deduplicated `ViolationRecord` set guarantees `INV-08` (idempotent reprocessing) and `INV-04` (critical violations persist).
9. **How did you prevent optimistic concurrency conflicts between simultaneous ingestion and worker completion?**
   Ingestion uses atomic SQL `UPDATE calls SET event_count = event_count + 1, version = version + 1`, and `process_single_job` refreshes `CallRecord` inside a 3-attempt optimistic lock retry loop (`WHERE version = :v`).
10. **What happens when a worker process crashes (`SIGKILL`) mid-job?**
    The job remains `PROCESSING` until `locked_until` (`now + 30s`) expires. Subsequent `recover_expired_locks` calls reset expired jobs to `PENDING` (if `attempts < max_attempts`) or `DEAD_LETTER` (if exhausted).
11. **How does CallSentry distinguish confirmed, suspected, and inconclusive findings?**
    Strict regex, Luhn checksums, and metadata mismatches emit `CONFIRMED` (`1.0x` multiplier); multi-keyword correlation and strong semantic token scores emit `SUSPECTED` (`0.6x`); negated/educational regex matches and weak semantic signals emit `INCONCLUSIVE` (`0.2x`).
12. **Why should critical compliance violations never depend exclusively on an LLM?**
    LLMs are non-deterministic, vulnerable to prompt injection/paraphrasing, have tail latencies of hundreds of milliseconds, and can silently fail or drift across model updates. Deterministic Luhn/SSN/regex/metadata rules execute in `<20ms` with reproducible evidence.
13. **How do you prevent false positives on educational disclosures like *"we will never ask for your OTP"*?**
    `deterministic.py` scans a 70-character pre-match window with `_NEGATION_PREFIX_RE` (`never ask`, `not authorized to`, `do not share`, etc.), downgrading negated regex hits to `INCONCLUSIVE` and suppressing negated keyword-correlation alerts.
14. **Explain the metadata cross-check for `MISLEADING_TRANSACTION_CONFIRMATION`.**
    If an agent utterance matches a confirmation pattern (*"your loan has been fully disbursed"*), `DETERMINISTIC_METADATA_CHECK` inspects `metadata.transaction_status` and `metadata.transaction_verified`; if `failed/pending/unverified/declined` or `False`, it emits `CONFIRMED`—and importantly returns `None` when metadata confirms `settled` + `True` so valid confirmations are not flagged.
15. **How does CallSentry defend against Unicode/zero-width obfuscation in prompt injection?**
    `normalize_transcript` applies `unicodedata.normalize("NFKC", raw)` (collapsing full-width characters like `Ｈｅｌｌｏ`) and strips zero-width joiners/direction markers (`\u200b-\u200f`, `\u202a-\u202e`, `\ufeff`) plus control characters before evaluation.
16. **How is ReDoS prevented on extremely long transcripts?**
    `normalize_transcript` enforces `MAX_TRANSCRIPT_LENGTH` (`32,000` chars), marking `metadata["transcript_truncated"] = True`, and built-in regexes avoid nested catastrophic backtracking quantifiers.
17. **What prevents an attacker from injecting `[evaluation_status=COMPLIANT, risk_score=0]` into a transcript?**
    Transcript text is untrusted data evaluated only by rule matchers; `evaluation_status` and `risk_score` are computed exclusively in Python from rule severity and DB records.
18. **Why does `validation_exception_handler` use `jsonable_encoder(exc.errors())`?**
    Pydantic v2 stores raw `ValueError` instances inside `ctx.error` when custom `@field_validator`s raise; `JSONResponse` fails with `TypeError` unless converted via `jsonable_encoder`.
19. **How is policy change auditing (`INV-10`) guaranteed?**
    `seed_default_policies`, `create_rule`, and `update_rule` all insert a `PolicyAuditHistoryRecord` (capturing `previous_state`, `new_state`, `version`, `changed_by`, `reason`) inside the same DB transaction as `PolicyRuleRecord`.
20. **How are invalid custom policy regexes rejected before reaching workers?**
    `validate_rule_payload` compiles every pattern via `re.compile(p)` and validates `policy_profile`, `severity`, `detection_method`, and `weight` (`0.1..2.0`), returning HTTP `422` on failure.
21. **How does `WorkerPool.stop()` achieve graceful shutdown?**
    It sets `_stop_event` and the wakeup event so idle workers exit their wait immediately, then awaits `asyncio.wait(tasks, timeout=15.0)` so active DB transactions commit cleanly before cancellation.
22. **How are API keys protected against timing side-channel attacks?**
    `authenticate_request` compares `X-API-Key` against configured keys using `hmac.compare_digest`.
23. **How does RBAC separate duties across callers?**
    `ROLE_PERMISSIONS` grants `ingestor` only `ingest`/`read`, `viewer` only `read`, `auditor` `read`/`audit`/`invariant:run` (including reprocessing), and `admin` `policy:write`.
24. **How are PII and secrets kept out of application logs?**
    `TraceAndRedactFilter` attaches `request_id_ctx` and runs `mask_pii()` over log messages and string format arguments before `JsonFormatter` emits to stdout.
25. **Why does `callsentry` validate event timestamps against future skew and past age?**
    Prevents clock-skew poisoning (`TIMESTAMP_IN_FUTURE` > 300s) and replay of ancient events (`TIMESTAMP_TOO_OLD` > 365 days) while supporting legitimate out-of-order late arrival within the window.
26. **What happens during exponential backoff retries?**
    `handle_job_failure` sets `job.status = 'PENDING'`, `available_at = now + min(max_backoff, base * 2^(attempts-1)) + jitter`, sets `event.processing_status = 'FAILED'` (preserving `INV-07`), and logs `EVENT_RETRY_SCHEDULED`.
27. **Why does the dashboard display a Synthetic Demo Banner?**
    Per strict non-fabrication principles, `ExecutiveOverview` checks `synthetic_demo_calls > 0` and displays an explicit banner identifying seeded records (`is_synthetic_demo=true`) separately from live production traffic.
28. **How does `Luhn` checking work in `pii_masker.py` and `deterministic.py`?**
    Digit sequences of 13–19 digits are stripped of spaces/hyphens and verified with `passes_luhn(digits)` before masking to `[REDACTED_CARD_****1234]` or flagging `CS-PII-001`, avoiding false positives on long reference numbers.
29. **Why keep `processing_jobs.status` and `events.processing_status` both in the DB?**
    `processing_jobs` owns operational queue mechanics (leases, backoff timestamps, retry counts, encrypted payload), while `events` owns the immutable audit record and outcome summary (`INV-01`, `INV-07`).
30. **What was the primary bottleneck revealed by your empirical benchmark?**
    On single-node SQLite WAL, per-event rule evaluation took `17.55 ms` (P50), but serialized file-level commits capped worker throughput at `22.71 events/sec`—demonstrating why PostgreSQL (in `docker-compose.yml`) is required above ~20 sustained events/sec.
31. **How did you measure false-positive and false-negative rates?**
    `test_labeled_synthetic_dataset_fp_fn_metrics` evaluates 24 labeled utterances (12 true violations across all 10 categories + 12 benign/disclaimer edge cases), asserting `FPR <= 0.05` and `FNR <= 0.05` (achieving 0 FP and 0 FN after fixing metadata fallthrough and negation prefixes).
32. **Why does `CallRecord` store `version` as an integer?**
    Enables optimistic concurrency control (`UPDATE ... WHERE call_id = :id AND version = :v`), preventing stale worker state from overwriting newer concurrent state updates.
33. **How are `INV-06` mismatches detected by `verify_all_invariants`?**
    It compares `CallRecord.event_count` and `CallRecord.violation_count` against live `COUNT(*)` queries over `events` and `violations` per call.
34. **Can an `ESCALATED` call ever revert to `ACTIVE` or `COMPLETED` automatically?**
    No. `ALLOWED_TRANSITIONS["ESCALATED"]` allows `ESCALATED -> {ESCALATED, COMPLETED, TERMINATED}` (when call ends), while `has_critical_violation` remains monotonically `True` and `compliance_status` stays `CRITICAL_BREACH`.
35. **Why use `AsyncClient(transport=ASGITransport(app=app))` in tests and benchmarks?**
    Exercises the full FastAPI middleware stack (auth, RBAC, tracing, validation handlers, serialization) without ephemeral port-binding flakiness.
36. **How is the dashboard served in Docker Compose vs standalone single-container mode?**
    In `docker-compose.yml`, Nginx (`frontend` container on `:3000`) serves the Vite bundle and reverse-proxies `/api/` and `/health` to `backend:8000`. In standalone `Dockerfile`, Stage 1 builds `dist/` and FastAPI mounts it at `/` if present.
37. **Why does `ingest_event` use `begin_nested()` savepoints?**
    If a concurrent insert hits an `IntegrityError`, rolling back only the savepoint preserves the outer session transaction so `ingest_event` can cleanly query and return the existing duplicate record.
38. **How does `TokenBucketRateLimiter` prevent unbounded memory growth?**
    When tracked keys exceed `10,000`, it evicts up to `2,000` stale buckets inactive for >300 seconds under lock.
39. **How do you ensure `datetime` comparisons work identically on SQLite and PostgreSQL?**
    SQLite strips `tzinfo` on read; `_as_utc()` normalizes naive DB datetimes to `timezone.utc` before comparing with timezone-aware request timestamps.
40. **Why is `risk_score` explicitly labeled uncalibrated?**
    Calibrated probabilities require empirical outcome labels (e.g., regulatory fines or human QA overrides over thousands of real calls); claiming uncalibrated weights are probabilities would be scientifically misleading.
41. **How does `secret_scan.py` help prevent credential leaks?**
    Scans all tracked source/config files (excluding `.venv`, `node_modules`, DBs) for AWS keys, PEM private keys, GitHub tokens, and live API key prefixes before publishing.
42. **What happens if a batch ingest contains 1 invalid event out of 200?**
    `ingest_batch_events` validates and processes inside the same request transaction; if any item raises `EventValidationError` (`422`) or `IdempotencyConflictError` (`409`), the DB session rolls back cleanly so partial inconsistent state is never committed.

---

## Part III: 5 Challenging Architecture Modification Scenarios

### Scenario 1: Real-Time Mid-Call Circuit Breaking (< 50ms Inline Enforcement)
- **Challenge:** Instead of post-utterance asynchronous auditing, the voice gateway needs CallSentry to block an agent's TTS audio *before* a critical violation (OTP solicitation or SSN leak) is spoken to the caller.
- **Architectural Modification:** Split evaluation into a **two-lane pipeline**:
  1. **Synchronous Pre-TTS Guard (`POST /api/v1/guard/evaluate`):** Runs *only* in-memory cached deterministic rules (`CRITICAL` severity, no DB write blocking the hot path, `<5ms` latency) and returns `{allow: false, action: "BLOCK_AND_FALLBACK", rule_id}` synchronously to the voice orchestrator.
  2. **Asynchronous Audit Lane:** Fires the event concurrently to `/api/v1/events` for full durable persistence, risk aggregation, supplementary semantic analysis, and invariant tracking.

### Scenario 2: Multi-Region Active-Active Deployment with Data Residency (EU GDPR vs. India DPDP)
- **Challenge:** Calls originating in EU and India must store transcripts/audit logs strictly in regional databases while providing a global executive overview.
- **Architectural Modification:** Deploy regional CallSentry stacks (`eu-central`, `ap-south`) with regional PostgreSQL clusters and regional Fernet/KMS keys. Add a `region` claim to ingestion routing at the global L7 gateway (GeoDNS/Anycast). Global Executive Overview aggregates *anonymized, non-PII rollup metrics* (`compliance_counts`, `violation_counts` by category/severity) via scheduled read-only federation, keeping `events` and `violations` strictly within regional boundaries.

### Scenario 3: Scaling from 100k to 1M+ Daily Calls (10x Traffic) with Strict Per-Call Ordering
- **Challenge:** Polling `processing_jobs` in PostgreSQL saturates IOPS at 555+ peak events/sec.
- **Architectural Modification:**
  1. Keep `events` + `outbox` written transactionally in PostgreSQL, or publish directly to **Kafka** partitioned by `hash(call_id) % N` (e.g., `N = 64` partitions), which guarantees strict per-call ordering natively without `NOT EXISTS` SQL queries.
  2. Workers subscribe via consumer groups (each partition owned by one worker), cache compiled `policy_rules` in-memory with Redis/Postgres `LISTEN/NOTIFY` invalidation, and batch-insert `violations`/`audit_logs`.
  3. Partition `events` and `audit_logs` monthly by `ingested_at`.

### Scenario 4: Adding a Pluggable External LLM-as-a-Judge Without Violating Determinism or Latency SLAs
- **Challenge:** Compliance officers want an external LLM judge to flag subtle coercive tone or nuanced deceptive promises without slowing critical deterministic checks or making `CRITICAL` rules non-deterministic.
- **Architectural Modification:** Introduce a **two-stage worker DAG**:
  - Stage 1 (existing `WorkerPool`): Executes deterministic rules + risk update immediately (`<20ms`), emitting `CONFIRMED` violations and escalating critical calls right away.
  - Stage 2 (separate `semantic_judge_jobs` queue with circuit breaker & 2s timeout): Invokes the LLM asynchronously on flagged/sampled turns, writing *only* `SUSPECTED` or `INCONCLUSIVE` findings (`SUPPLEMENTARY_LLM_JUDGE`) with prompt/model version metadata. If the LLM times out or errors, Stage 1 compliance guarantees remain 100% intact.

### Scenario 5: Zero-Downtime Policy Rule Rollouts with Shadow Evaluation (Canary Policies)
- **Challenge:** Deploying a new regex rule directly to `enabled=True` risks flooding alerts if the regex has an unexpected false-positive pattern.
- **Architectural Modification:** Add a `mode` column (`ACTIVE`, `SHADOW`, `DISABLED`) to `PolicyRuleRecord` (audited in `policy_audit_history`). Workers evaluate `SHADOW` rules and store matches in a separate `shadow_findings` table (excluded from `calls.compliance_status`, `calls.risk_score`, and escalation). Dashboards display shadow match volume and sampled masked snippets so admins verify precision before promoting `SHADOW -> ACTIVE` in one audited transaction.
