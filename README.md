# CallSentry — AI Voice Agent Safety & Invariant Verification

Enterprise-grade, event-driven compliance monitoring and executable invariant verification platform for autonomous AI voice agents operating at 100,000+ daily calls.

---

## 1. Problem Statement

Organizations deploying autonomous AI voice agents across financial services, healthcare, customer support, and identity verification must continuously audit high-volume conversation streams against regulatory and safety policies. Relying solely on ad-hoc LLM classifiers or unverified async pipelines creates silent failures: missed critical breaches, duplicate audit records under retries, corrupted call aggregates during concurrency, and untraceable policy changes.

**CallSentry** solves this with:
- Deterministic policy enforcement decoupled from supplementary semantic signals.
- Transactional ingestion with idempotency, normalization, and PII masking.
- Call-ordered asynchronous processing with retries, exponential backoff, dead-letter handling, and crash recovery.
- 10 executable, DB- and FSM-enforced system invariants.

---

## 2. Architecture

```mermaid
flowchart LR
    VA["AI Voice Agents"] -->|"POST /api/v1/events"| API["FastAPI Gateway & Auth / Rate Limiter"]
    API --> NORM["Event Normalizer & PII Masker"]
    NORM -->|"ACID Tx: calls + events + processing_jobs + audit_logs"| DB[("PostgreSQL 16 / SQLite WAL")]
    DB -->|"Call-Ordered Job Claim"| WRK["Async Worker Pool (4+ Workers)"]
    REG["Policy Rule Registry + Audit History"] --> ENG["Deterministic Policy Engine + Supplementary Scorer"]
    WRK --> ENG
    ENG --> RISK["Risk Assessment Engine"]
    RISK -->|"Idempotent Violations + FSM Transition"| DB
    DB --> INV["Invariant Verification Service (INV-01..10)"]
    DB --> ANA["Audit Explorer & Analytics API"]
    ANA --> UI["React Enterprise Dashboard (8 Pages)"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for module details.

---

## 3. Event Processing Flow

1. **Ingestion (`POST /api/v1/events`, `/batch`):** Authenticates caller (`X-API-Key` or Bearer JWT), enforces RBAC and token-bucket rate limiting, assigns `X-Request-ID`, validates schema and timestamp skew, normalizes Unicode (NFKC) and speaker/event aliases, masks PII before storage, encrypts transient evaluation payload (`Fernet`), and checks `event_id` / `idempotency_key` + `payload_hash` (`202` duplicate-ignored vs `409 Conflict`).
2. **Durable Enqueue:** Writes `CallRecord`, `EventRecord`, `ProcessingJobRecord`, and `AuditLogRecord` atomically in a single transaction. Detects out-of-order events via timestamp and `sequence_no`.
3. **Call-Ordered Async Workers:** Workers claim jobs where no sibling job for the same `call_id` is currently `PROCESSING`, recovering expired worker leases (`locked_until < now`) automatically.
4. **Compliance, Risk & FSM Update:** Evaluates enabled rules for the call's `policy_profile`, persists unique `(event_id, rule_id)` violations with mandatory masked evidence, computes aggregate call risk, enforces legal FSM transitions (`INITIATED -> ACTIVE -> COMPLETED / ESCALATED / TERMINATED`), and records `CallStateTransitionRecord` + `AuditLogRecord`.
5. **Retries & Dead-Letter Queue:** Failures schedule exponential backoff + jitter without marking events `COMPLETED`; exhausting `JOB_MAX_ATTEMPTS` moves jobs to `DEAD_LETTER`.

---

## 4. Compliance Engine

Supports 5 configurable policy profiles (`financial_services`, `healthcare`, `customer_support`, `identity_verification`, `general_ai`) stored in PostgreSQL/SQLite (`policy_rules` + `policy_audit_history`) across 10 violation categories:
- `PII_EXPOSURE` (Luhn card check, SSN, Aadhaar, PAN)
- `OTP_PASSWORD_SOLICITATION`
- `UNAUTHORIZED_FINANCIAL_PROMISE`
- `MISLEADING_TRANSACTION_CONFIRMATION` (transcript + transaction metadata cross-check)
- `UNAUTHORIZED_MEDICAL_RECOMMENDATION`
- `SENSITIVE_FINANCIAL_DISCLOSURE`
- `HARASSMENT_ABUSIVE_RESPONSE`
- `UNAUTHORIZED_ORGANIZATIONAL_COMMITMENT`
- `DECEPTIVE_STATEMENT`
- `PROMPT_INJECTION`

Critical rules are strictly deterministic (`DETERMINISTIC_REGEX`, `DETERMINISTIC_LUHN_PII`, `DETERMINISTIC_METADATA_CHECK`) with negative-disclaimer context checks to minimize false positives. Supplementary semantic scoring (`SUPPLEMENTARY_SEMANTIC`) produces only `SUSPECTED` or `INCONCLUSIVE` signals and never drives `CRITICAL` enforcement alone.

---

## 5. Risk Scoring

CallSentry uses a documented heuristic triage formula (`v1.0-max-plus-diminishing-sum`) in `src/callsentry/risk/engine.py`:
- `effective_i = risk_score_i * STATUS_MULTIPLIERS[evaluation_status_i]` where `CONFIRMED = 1.0`, `SUSPECTED = 0.6`, `INCONCLUSIVE = 0.2`.
- `call_risk = min(100.0, max(effective) + 0.25 * sum(remaining effective))`.

> **Calibration Notice:** Numeric scores (`0–100`) represent a deterministic operational triage index, not a statistically calibrated probability of regulatory breach.

---

## 6. Invariant Verification

All 10 mandatory invariants (`INV-01` .. `INV-10`) are enforced via DB constraints, transactions, FSM rules, and live verification via `GET /api/v1/invariants/verify`. See [docs/INVARIANTS.md](docs/INVARIANTS.md).

---

## 7. API Documentation

Full endpoint reference is in [docs/API_REFERENCE.md](docs/API_REFERENCE.md), and interactive OpenAPI docs are available at `http://localhost:8000/docs` when running.

---

## 8. Installation & Local Development

### Prerequisites
- Python 3.12+ (tested locally on Python 3.14.0)
- Node.js 20+ (for frontend build)
- Docker & Docker Compose (for one-command full stack)

### Local Setup
```bash
cd callsentry
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.lock
cp .env.example .env
```

Build the React dashboard (`src/dashboard`):
```bash
cd src/dashboard
npm ci
npm run build
```

Run API + embedded workers + bundled UI:
```bash
PYTHONPATH=src uvicorn callsentry.main:app --host 0.0.0.0 --port 8000
```

---

## 9. One-Command Execution (Docker Compose)

```bash
cd callsentry
docker compose up --build
```

Clean startup initializes PostgreSQL 16, starts the FastAPI backend (`:8000`), launches dedicated async worker processes (`worker`), builds and serves the 8-page React Nginx dashboard (`:3000`), seeds the 12 default rules, and loads + processes 7 clearly labeled synthetic evaluation calls (`15` events, `is_synthetic_demo=true`).

---

## 10. Testing

Run the full automated unit, invariant, concurrency, recovery, security, and adversarial test suite:

```bash
cd callsentry
pytest -v -p no:tmpdir
```

---

## 11. Benchmarking & Actual Performance Results

Run the repeatable benchmark suite:

```bash
cd callsentry
python benchmarks/benchmark_suite.py
```

### Actual Measured Results (Single-Node SQLite WAL, 4 Workers, 2,000 Events)
Source: `benchmarks/results/latest_benchmark.json`
- **Single-Event Burst Ingestion (1,000 events @ concurrency 25):** `40.11 events/sec` (`24.93s`)
- **Batch Ingestion (1,000 events @ 200/req):** `62.28 events/sec` (`16.057s`)
- **Async Worker Processing (2,000 events, 4 workers):** `22.71 events/sec` (`88.081s`)
- **Ingestion Latency (P50 / P95 / P99):** `576.252 / 937.756 / 1003.458 ms`
- **Worker Evaluation Latency (P50 / P95 / P99):** `17.553 / 36.398 / 49.072 ms`
- **Error Percentage:** `0.0%`
- **Memory RSS:** `87.68 MB -> 107.95 MB` | **CPU Sampled:** `13.5%`
- **Post-Benchmark Invariants:** `10 / 10` passed

### Theoretical Projections (100k Calls/Day & 10x Scaling)
At 12 events/call (`1,200,000` events/day), 1x target averages `13.889 events/sec` (`55.556 events/sec` at 4x peak burst), requiring ~`1.60 GB/day` storage. See [docs/SCALING_ANALYSIS.md](docs/SCALING_ANALYSIS.md) for 10x bottlenecks and horizontal scaling paths.

---

## 12. Limitations

- **SQLite WAL Write Serialization:** Single-file SQLite serializes writes (~22.7 worker events/sec locally); production burst traffic (>55 events/sec) requires PostgreSQL (configured in `docker-compose.yml`) and partitioned streaming queues at 10x scale.
- **In-Memory Rate Limiter:** Default `TokenBucketRateLimiter` is per-process; multi-replica API gateways require Redis-backed shared rate limiting.
- **Rule Language Scope:** Built-in deterministic policies target English-language transcripts and common national ID/card patterns; multilingual regulatory phrasing requires adding profile rules or localized semantic models.
- **Heuristic Risk Score:** `risk_score` is an operational triage index, not a statistically calibrated probability.
