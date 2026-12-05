Submission Header: Problem 4 – AI Voice Agent Safety & Invariant Verification

Candidate Name: Charitha Vemuri

Institution & Roll Identifier: VIT-AP University | 23BCE7348

GitHub Repository Link: https://github.com/Charitha5775/callsentry

Target Commit Hash: 5e5dbb57ecaf555f7c5a939dd31127bdc5fe373b

## 1. Problem Definition

Autonomous AI voice agents handling 100,000 daily calls across regulated domains risk PII leakage, OTP/password solicitation, unauthorized financial or medical promises, deceptive claims, and prompt injection. Auditing these conversations reliably requires continuous policy enforcement, transparent risk classification, strict audit traceability, and executable invariants that hold under duplicates, out-of-order events, concurrent workers, and crashes.

## 2. Solution Approach with Use Case

CallSentry is an event-driven compliance monitoring and invariant verification platform supporting five policy profiles: `financial_services`, `healthcare`, `customer_support`, `identity_verification`, and `general_ai`. In a financial lending use case, an agent event claiming guaranteed loan approval while soliciting a 6-digit OTP is normalized, masked, evaluated deterministically against the `financial_services` rule profile, assigned a `CRITICAL_BREACH` status with masked evidence, and escalated monotonically so subsequent clean events cannot erase the finding.

## 3. User Interface Design

The React + TypeScript enterprise dashboard provides eight API-backed views: Executive Overview, Live Call Monitoring (with synthetic event ingestion), Compliance Violations, Call Audit Explorer (timeline, masked transcripts, state transitions, and idempotent reprocessing), Agent Performance, Policy Registry (rule creation, toggling, and audit history), Risk Analytics, and System Health (live queue depth, latency, and executable 10-invariant verification). Any loaded synthetic evaluation records are explicitly badged as demo data.

## 4. System Architecture & Technical Approach

CallSentry uses a modular FastAPI backend, PostgreSQL 16 (with SQLite WAL support for standalone testing), dedicated async workers (`worker_runner`), and an Nginx-served React SPA:
- **Ingestion & Normalization:** Validates schemas, timestamp bounds, and payload hashes; enforces API-key/JWT RBAC and token-bucket rate limiting; masks PII in stored `events`; and encrypts transient evaluation payloads with Fernet.
- **Compliance Engine:** Separates deterministic rules (Luhn/SSN checks, regex with negative-disclaimer context filtering, and metadata cross-checks) from supplementary semantic scoring. Critical rules never depend exclusively on semantic signals.
- **Risk Engine:** Computes a documented heuristic triage index (`0–100`) distinguishing `CONFIRMED`, `SUSPECTED`, and `INCONCLUSIVE` findings.

## 5. Invariants, Concurrency & Edge Conditions

CallSentry verifies ten executable invariants (`INV-01` to `INV-10`) via database constraints, ACID transactions, and `GET /api/v1/invariants/verify`:
1. Every accepted event creates a `ProcessingJobRecord` and tracks outcome (`COMPLETED` requires `processed_at`).
2. `event_id` primary keys, `idempotency_key`, and `UNIQUE(event_id, rule_id)` prevent duplicate audit records.
3. DB `CHECK` constraints enforce non-empty evidence on all `CONFIRMED` violations.
4. Critical violations set monotonic `has_critical_violation` flags that cannot silently clear.
5. Call lifecycle transitions obey an explicit FSM logged in `call_state_transitions`.
6. Per-call job claiming ensures at most one `PROCESSING` job per `call_id`, paired with atomic SQL `event_count` increments and optimistic `calls.version` retries.
7. Failures trigger exponential backoff + jitter or `DEAD_LETTER`, never `COMPLETED`.
8. Reprocessing preserves unique violations and deterministically recomputes call risk.
9. Foreign keys bind every violation and audit log to its source event and call.
10. Policy changes record immutable snapshots in `policy_audit_history`.

Automated tests (`31/31` passing) prove all invariants, concurrency safety, crash-lease recovery, out-of-order escalation, adversarial inputs, and false-positive/false-negative bounds.

## 6. Empirical Benchmarks & Performance Metrics

Measured locally on single-node SQLite WAL (4 workers, 2,000 events: 1,000 burst @ 25 concurrency + 1,000 batch @ 200/req):
- **Single-Event Burst Ingestion:** `40.11 events/sec` (`P50 576.25 ms`, `P95 937.76 ms`, `P99 1003.46 ms`)
- **Batch Ingestion:** `62.28 events/sec`
- **Worker Processing:** `22.71 events/sec` (per-event evaluation `P50 17.55 ms`, `P95 36.40 ms`, `P99 49.07 ms`)
- **Error Rate:** `0.0%` | **Memory RSS:** `87.68 -> 107.95 MB` | **CPU:** `13.5%` | **Invariants:** `10/10`

Theoretical 100k calls/day (`12` events/call) averages `13.89 events/sec` (`55.56 events/sec` at 4x peak), ~`1.60 GB/day`.

## 7. Trade-Off Analysis & Scalability Limits

Using a relational durable job table avoids external broker complexity for 1x workloads while preserving ACID invariants, at the cost of write contention under SQLite and polling overhead at 10x scale (`1M calls/day`, `555.56 peak events/sec`). Scaling to 10x requires PostgreSQL partitioning, Redis-backed distributed rate limiting, in-memory rule caching, and migrating job dispatch to call-ID-partitioned Kafka or Redis Streams.

## 8. AI Assistance Audit Log

AI coding assistance was used for boilerplate scaffolding, test case drafting, and documentation formatting. All architectural designs, invariant constraints, regex/Luhn rules, and empirical runs were independently executed and verified against live tests and benchmarks (`31` pytest cases, `benchmark_suite.py`, and `docker compose up --build`).
