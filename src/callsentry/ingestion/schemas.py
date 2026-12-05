"""Pydantic v2 schemas for event ingestion and structured responses."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class SpeakerRole(str, Enum):
    AGENT = "AGENT"
    CUSTOMER = "CUSTOMER"
    SYSTEM = "SYSTEM"
    SUPERVISOR = "SUPERVISOR"


class EventType(str, Enum):
    CALL_STARTED = "CALL_STARTED"
    UTTERANCE = "UTTERANCE"
    TOOL_CALL = "TOOL_CALL"
    TRANSFER = "TRANSFER"
    CALL_ENDED = "CALL_ENDED"
    HEARTBEAT = "HEARTBEAT"


class PolicyProfileName(str, Enum):
    FINANCIAL_SERVICES = "financial_services"
    HEALTHCARE = "healthcare"
    CUSTOMER_SUPPORT = "customer_support"
    IDENTITY_VERIFICATION = "identity_verification"
    GENERAL_AI = "general_ai"


class IngestEventRequest(BaseModel):
    """Canonical inbound conversation event payload."""

    event_id: str = Field(..., min_length=1, max_length=128)
    call_id: str = Field(..., min_length=1, max_length=128)
    agent_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)
    timestamp: datetime
    speaker: str = Field(..., min_length=1, max_length=32)
    transcript: str = Field(default="", max_length=200000)
    event_type: str = Field(..., min_length=1, max_length=64)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    policy_profile: str = Field(default="general_ai", min_length=1, max_length=64)
    sequence_no: int = Field(default=0, ge=0, le=1_000_000)
    idempotency_key: Optional[str] = Field(default=None, max_length=160)
    is_synthetic_demo: bool = Field(default=False)

    @field_validator("event_id", "call_id", "agent_id", "session_id", mode="before")
    @classmethod
    def strip_ids(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Identifier must be a non-empty string")
        return v.strip()

    @field_validator("timestamp", mode="after")
    @classmethod
    def ensure_timezone(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)

    @field_validator("metadata", mode="before")
    @classmethod
    def ensure_dict_metadata(cls, v: Any) -> Dict[str, Any]:
        if v is None:
            return {}
        if not isinstance(v, dict):
            raise ValueError("metadata must be a JSON object")
        return v


class BatchIngestRequest(BaseModel):
    events: List[IngestEventRequest] = Field(..., min_length=1, max_length=500)


class IngestEventResponse(BaseModel):
    status: str  # accepted | duplicate_ignored
    event_id: str
    call_id: str
    job_status: str
    trace_id: str
    out_of_order: bool = False
    message: str


class BatchIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    results: List[IngestEventResponse]
