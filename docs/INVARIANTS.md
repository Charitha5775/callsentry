# CallSentry Executable Invariants

CallSentry enforces 10 mandatory invariants across database constraints, transactional services, finite state machine rules, and the live executable verifier (`GET /api/v1/invariants/verify`).

| ID | Invariant | Enforcement Mechanism | Automated Proof |
| --- | --- | --- | --- |
| **INV-01** | Every accepted event has a traceable processing outcome. | `events` + `processing_jobs` created in one ACID tx; DB `CHECK` requires `processed_at IS NOT NULL` when `COMPLETED`. | `tests/test_invariants.py::test_all_ten_mandatory_invariants` |
| **INV-02** | Duplicate events do not produce duplicate audit records. | `events.event_id` PK, `idempotency_key` UNIQUE, `payload_hash` check, `uq_violation_event_rule` UNIQUE `(event_id, rule_id)`. | `tests/test_ingestion.py`, `tests/test_invariants.py` |
| **INV-03** | Every confirmed violation contains evidence. | Application guard + DB `CHECK (evaluation_status != 'CONFIRMED' OR length(trim(evidence)) > 0)`. | `test_db_constraint_rejects_confirmed_violation_without_evidence` |
| **INV-04** | Critical violations cannot silently disappear. | Append-only `violations`; monotonic `calls.has_critical_violation` flag and `CRITICAL_BREACH` status never cleared by later clean events. | `test_all_ten_mandatory_invariants`, `test_out_of_order_late_violation_escalates_completed_call` |
| **INV-05** | Call state transitions follow valid lifecycle rules. | `ALLOWED_TRANSITIONS` FSM in `state_machine.py`, DB `CHECK` on `calls.status`, immutable `call_state_transitions` log. | `test_fsm_rejects_illegal_state_regression` |
| **INV-06** | Concurrent processing preserves event/audit integrity. | Atomic SQL `event_count + 1` updates, per-call serialized job claiming, optimistic `calls.version` retry loop. | `tests/test_concurrency.py` |
| **INV-07** | Failed processing is never marked successful. | `handle_job_failure` sets `PENDING` (retry) or `DEAD_LETTER` and `events.processing_status` (`FAILED`/`DEAD_LETTER`), never `COMPLETED`. | `test_all_ten_mandatory_invariants`, `tests/test_pipeline_recovery.py` |
| **INV-08** | Reprocessing remains idempotent. | `reprocess_event` preserves existing `(event_id, rule_id)` violations and recomputes `calls.risk_score` from unique violations. | `test_all_ten_mandatory_invariants` |
| **INV-09** | Every audit finding references its source event. | Non-null `FOREIGN KEY (event_id) REFERENCES events(event_id)` and `call_id` on `violations` and `audit_logs`. | `verify_all_invariants` (`INV-09`) |
| **INV-10** | Policy changes have an audit history. | Every `create_rule`, `update_rule`, and seed inserts `PolicyAuditHistoryRecord` in the same DB transaction. | `test_configurable_custom_rule_and_audit_history`, `verify_all_invariants` (`INV-10`) |

## Out-of-Order Events & Worker Crash Recovery

- **Out-of-Order Events:** When an event arrives with `event_timestamp < call.last_event_at` or `sequence_no < max(sequence_no)`, ingestion flags `out_of_order = True` without rejecting valid late telemetry. If a call is already `COMPLETED`, a late critical utterance still runs through compliance evaluation and legally transitions `COMPLETED -> ESCALATED` via the FSM.
- **Worker Crashes:** Workers hold a bounded lease (`locked_until = now + JOB_LOCK_TIMEOUT_SECONDS`). On startup and before claiming work, `recover_expired_locks` reclaims expired `PROCESSING` leases back to `PENDING` (or `DEAD_LETTER` if `attempts >= max_attempts`).
