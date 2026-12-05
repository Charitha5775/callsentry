"""SQLAlchemy ORM models with relational invariants, constraints, and audit tables."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class CallRecord(Base):
    """Aggregate call state, compliance classification, and risk summary."""

    __tablename__ = "calls"

    call_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    policy_profile: Mapped[str] = mapped_column(String(64), nullable=False, default="general_ai", index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="INITIATED", index=True)
    compliance_status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLIANT", index=True)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW", index=True)
    has_critical_violation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    violation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    events: Mapped[List["EventRecord"]] = relationship(back_populates="call", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint(
            "status IN ('INITIATED', 'ACTIVE', 'ESCALATED', 'COMPLETED', 'TERMINATED')",
            name="ck_calls_valid_status",
        ),
        CheckConstraint(
            "compliance_status IN ('COMPLIANT', 'WARNING', 'NON_COMPLIANT', 'CRITICAL_BREACH')",
            name="ck_calls_valid_compliance_status",
        ),
        CheckConstraint("risk_score >= 0.0 AND risk_score <= 100.0", name="ck_calls_risk_bounds"),
    )


class EventRecord(Base):
    """Normalized ingested conversation event with processing status and outcome."""

    __tablename__ = "events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(160), nullable=True, unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    call_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    transcript_masked: Mapped[str] = mapped_column(Text, nullable=False, default="")
    transcript_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_profile: Mapped[str] = mapped_column(String(64), nullable=False, default="general_ai")
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    out_of_order: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    outcome_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rules_evaluated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="-")
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    call: Mapped["CallRecord"] = relationship(back_populates="events")

    __table_args__ = (
        CheckConstraint(
            "processing_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'DEAD_LETTER')",
            name="ck_events_valid_processing_status",
        ),
        CheckConstraint(
            "processing_status != 'COMPLETED' OR processed_at IS NOT NULL",
            name="ck_events_completed_has_timestamp",
        ),
        Index("ix_events_call_seq_ts", "call_id", "sequence_no", "event_timestamp"),
    )


class ProcessingJobRecord(Base):
    """Durable queue job for asynchronous worker execution, retries, and dead-letter handling."""

    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, unique=True
    )
    call_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    locked_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    encrypted_transcript: Mapped[str] = mapped_column(Text, nullable=False, default="")
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reprocess_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'DEAD_LETTER')",
            name="ck_jobs_valid_status",
        ),
        Index("ix_jobs_poll", "status", "available_at", "call_id", "sequence_no"),
    )


class ViolationRecord(Base):
    """Immutable compliance violation finding anchored to a source event and call."""

    __tablename__ = "violations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    violation_uid: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    call_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    policy_profile: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    evaluation_status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    detection_method: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_remediation: Mapped[str] = mapped_column(Text, nullable=False)
    policy_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    __table_args__ = (
        UniqueConstraint("event_id", "rule_id", name="uq_violation_event_rule"),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_violations_valid_severity",
        ),
        CheckConstraint(
            "evaluation_status IN ('CONFIRMED', 'SUSPECTED', 'INCONCLUSIVE')",
            name="ck_violations_valid_eval_status",
        ),
        CheckConstraint(
            "evaluation_status != 'CONFIRMED' OR length(trim(evidence)) > 0",
            name="ck_confirmed_violation_requires_evidence",
        ),
        CheckConstraint("risk_score >= 0.0 AND risk_score <= 100.0", name="ck_violations_risk_bounds"),
    )


class PolicyRuleRecord(Base):
    """Configurable compliance rule stored in DB with version tracking."""

    __tablename__ = "policy_rules"

    rule_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    policy_profile: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detection_method: Mapped[str] = mapped_column(String(32), nullable=False)
    patterns_json: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    keywords_json: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    speaker_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="ANY")
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    recommended_remediation: Mapped[str] = mapped_column(Text, nullable=False)
    policy_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_policy_valid_severity",
        ),
    )


class PolicyAuditHistoryRecord(Base):
    """Immutable audit log for every policy rule creation, update, toggle, or archival."""

    __tablename__ = "policy_audit_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="policy_update")
    previous_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    new_state: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class AuditLogRecord(Base):
    """Structured traceability record connecting events, rule evaluations, state transitions, and findings."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_uid: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    call_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class CallStateTransitionRecord(Base):
    """Ordered audit trail of every call FSM transition."""

    __tablename__ = "call_state_transitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("calls.call_id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(256), nullable=False)
    transitioned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
