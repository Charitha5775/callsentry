# CallSentry API Reference

All `/api/v1/*` endpoints require authentication via `X-API-Key: <key>` or `Authorization: Bearer <jwt>` when `AUTH_REQUIRED=true`. Every response includes `X-Request-ID` for end-to-end trace correlation.

## Authentication & Health
- `GET /health` *(public)* — Liveness, database connectivity, embedded worker status.
- `POST /api/v1/auth/token` *(any valid API key)* — Exchanges an API key for an 8-hour HS256 JWT.
- `GET /api/v1/health` *(role: viewer+)* — Queue counts (`PENDING`, `PROCESSING`, `COMPLETED`, `FAILED`, `DEAD_LETTER`), worker counts, average latency, RSS memory, CPU %.

## Event Ingestion
- `POST /api/v1/events` *(role: ingestor, admin)* — Ingests a single event (`202 Accepted`), returns `status: "accepted" | "duplicate_ignored"`. Returns `409 Conflict` if `event_id`/`idempotency_key` is reused with a different payload hash, `422` on schema/timestamp errors, `429` on rate limit.
- `POST /api/v1/events/batch` *(role: ingestor, admin)* — Batch ingests up to 500 events per request.
- `GET /api/v1/events/{event_id}` *(role: viewer+)* — Returns masked event data, processing status, latency, and job state.
- `POST /api/v1/events/{event_id}/reprocess` *(role: auditor, admin)* — Triggers idempotent reprocessing.

## Calls, Violations & Audit Trail
- `GET /api/v1/calls` *(role: viewer+)* — Filters: `agent_id`, `call_id`, `status`, `compliance_status`, `policy_profile`, `risk_level`, `date_from`, `date_to`, `limit`, `offset`.
- `GET /api/v1/calls/{call_id}/audit` *(role: viewer+)* — Returns full call audit record: metadata, ordered events, violations with masked evidence, FSM state transitions, and audit timeline.
- `GET /api/v1/violations` *(role: viewer+)* — Filters: `agent_id`, `call_id`, `severity`, `category`, `evaluation_status`, `policy_profile`, `date_from`, `date_to`.

## Policy Registry & Invariants
- `GET /api/v1/policies` *(role: viewer+)* — Lists configurable rules (optional `policy_profile` filter).
- `POST /api/v1/policies` *(role: admin)* — Creates a rule with regex validation and records `CREATED` in `policy_audit_history`.
- `PATCH /api/v1/policies/{rule_id}` *(role: admin)* — Updates or toggles rule and records `UPDATED`/`ENABLED`/`DISABLED` in `policy_audit_history`.
- `GET /api/v1/policies/history` *(role: viewer+)* — Lists immutable policy change audit history.
- `GET /api/v1/invariants/verify` *(role: viewer+)* — Executes live checks for `INV-01` through `INV-10`.

## Analytics
- `GET /api/v1/analytics/overview` *(role: viewer+)* — Executive KPIs, risk distribution, severity/evaluation breakdowns, latency percentiles (P50/P95/P99).
- `GET /api/v1/analytics/trends` *(role: viewer+)* — Hourly violation count and risk trends.
- `GET /api/v1/analytics/agents` *(role: viewer+)* — Per-agent compliance rate and risk summary.
