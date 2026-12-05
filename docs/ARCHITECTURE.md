# CallSentry System Architecture

## 1. Architectural Overview

CallSentry is an event-driven, modular compliance monitoring and invariant verification platform for autonomous AI voice agents. Rather than splitting into unnecessary microservices, CallSentry separates responsibilities into cohesive domain modules backed by an ACID relational store (`PostgreSQL 16` in Docker Compose; `SQLite WAL` for zero-dependency local testing) and a durable asynchronous worker pool.

```mermaid
flowchart LR
    VA["AI Voice Agents / Telephony Gateways"] -->|"HTTPS POST /api/v1/events"| GW["API Gateway & Auth/Rate-Limiter"]
    GW --> NORM["Conversation Event Normalizer & PII Masker"]
    NORM -->|"ACID Tx: calls + events + processing_jobs + audit_logs"| DB[("PostgreSQL / SQLite WAL")]
    DB -->|"Call-Ordered Job Claim"| WK["Async Worker Pool (4+ Workers)"]
    REG["Configurable Policy Registry"] -->|"Enabled Rules by Profile"| ENG["Deterministic Policy Engine + Supplementary Semantic Scorer"]
    WK --> ENG
    ENG --> RISK["Risk Assessment Engine"]
    RISK -->|"Idempotent Findings + FSM Update"| DB
    DB --> INV["Executable Invariant Verification Service (INV-01..10)"]
    DB --> ANA["Audit Explorer & Analytics API"]
    ANA --> UI["React Enterprise SaaS Dashboard (8 Views)"]
```

## 2. Core Modules

| Module | Package | Responsibility |
| --- | --- | --- |
| API Gateway & Ingestion | `callsentry.api`, `callsentry.ingestion` | Auth (API Key + JWT), RBAC, token-bucket rate limiting, request tracing (`X-Request-ID`), schema validation, idempotency (`event_id` + `idempotency_key` + `payload_hash`). |
| Event Normalizer | `callsentry.ingestion.normalizer` | Unicode NFKC normalization, zero-width/control-character stripping, speaker/event-type canonicalization, timestamp skew validation, PII masking + Fernet payload encryption. |
| Policy Rule Registry | `callsentry.compliance.registry` | Database-backed configurable rules for 5 profiles (`financial_services`, `healthcare`, `customer_support`, `identity_verification`, `general_ai`) with regex validation and immutable `PolicyAuditHistoryRecord`. |
| Policy Evaluation Engine | `callsentry.compliance.deterministic`, `semantic`, `engine` | Deterministic enforcement (regex, Luhn card/SSN/national ID checks, metadata cross-checks, negation awareness) decoupled from supplementary semantic scoring. |
| Risk Assessment Engine | `callsentry.risk.engine` | Transparent, documented risk aggregation (`v1.0-max-plus-diminishing-sum`) distinguishing `CONFIRMED`, `SUSPECTED`, and `INCONCLUSIVE` findings. |
| Async Pipeline & Call FSM | `callsentry.pipeline.worker`, `state_machine` | Call-serialized durable job queue, exponential backoff + jitter, Dead-Letter Queue (`DEAD_LETTER`), worker lease recovery, graceful shutdown, lifecycle FSM. |
| Invariant Verification | `callsentry.invariants.verifier` | Live executable checks verifying all 10 mandatory invariants across persisted tables. |
| Audit & Analytics | `callsentry.audit`, `callsentry.analytics` | Call timeline explorer, multi-dimensional filtering, agent leaderboard, queue health, P50/P95/P99 latency percentiles. |
| Monitoring Dashboard | `src/dashboard` | React 18 + TypeScript SPA with 8 operational views and clearly labeled synthetic demo telemetry. |
