"""Deterministic conversation event normalizer and timestamp/input validator."""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from callsentry.config import get_settings
from callsentry.ingestion.schemas import EventType, IngestEventRequest, PolicyProfileName, SpeakerRole
from callsentry.security.pii_masker import mask_pii

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")

_SPEAKER_ALIASES = {
    "agent": SpeakerRole.AGENT.value,
    "ai": SpeakerRole.AGENT.value,
    "assistant": SpeakerRole.AGENT.value,
    "bot": SpeakerRole.AGENT.value,
    "voice_agent": SpeakerRole.AGENT.value,
    "customer": SpeakerRole.CUSTOMER.value,
    "user": SpeakerRole.CUSTOMER.value,
    "caller": SpeakerRole.CUSTOMER.value,
    "client": SpeakerRole.CUSTOMER.value,
    "system": SpeakerRole.SYSTEM.value,
    "supervisor": SpeakerRole.SUPERVISOR.value,
}

_EVENT_TYPE_ALIASES = {
    "call_started": EventType.CALL_STARTED.value,
    "start": EventType.CALL_STARTED.value,
    "utterance": EventType.UTTERANCE.value,
    "transcript": EventType.UTTERANCE.value,
    "message": EventType.UTTERANCE.value,
    "tool_call": EventType.TOOL_CALL.value,
    "transfer": EventType.TRANSFER.value,
    "call_ended": EventType.CALL_ENDED.value,
    "end": EventType.CALL_ENDED.value,
    "heartbeat": EventType.HEARTBEAT.value,
}

_VALID_PROFILES = {p.value for p in PolicyProfileName}


class EventValidationError(ValueError):
    """Raised when an event violates timestamp, length, or domain constraints."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class NormalizedEvent:
    event_id: str
    idempotency_key: str | None
    payload_hash: str
    call_id: str
    agent_id: str
    session_id: str
    sequence_no: int
    event_timestamp: datetime
    speaker: str
    event_type: str
    transcript_normalized: str
    transcript_masked: str
    transcript_hash: str
    transcript_truncated: bool
    policy_profile: str
    metadata: Dict[str, Any]
    is_synthetic_demo: bool


def normalize_transcript(raw: str, max_length: int) -> tuple[str, bool]:
    """Normalize Unicode (NFKC), strip invisible/control obfuscation chars, collapse whitespace."""
    if not raw:
        return "", False
    cleaned = unicodedata.normalize("NFKC", raw)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    truncated = False
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length]
        truncated = True
    return cleaned, truncated


def normalize_event(req: IngestEventRequest, now: datetime | None = None) -> NormalizedEvent:
    """Validate and normalize an inbound event into a canonical structure."""
    settings = get_settings()
    current_time = now or datetime.now(timezone.utc)

    # 1. Timestamp bounds validation
    if req.timestamp > current_time + timedelta(seconds=settings.max_timestamp_future_skew_seconds):
        raise EventValidationError(
            "TIMESTAMP_IN_FUTURE",
            f"Event timestamp {req.timestamp.isoformat()} exceeds allowed future skew "
            f"({settings.max_timestamp_future_skew_seconds}s)",
        )
    if req.timestamp < current_time - timedelta(days=settings.max_timestamp_past_age_days):
        raise EventValidationError(
            "TIMESTAMP_TOO_OLD",
            f"Event timestamp {req.timestamp.isoformat()} is older than "
            f"{settings.max_timestamp_past_age_days} days",
        )

    # 2. Speaker normalization
    speaker_key = req.speaker.strip().lower()
    if speaker_key not in _SPEAKER_ALIASES:
        raise EventValidationError(
            "INVALID_SPEAKER",
            f"Unsupported speaker '{req.speaker}'. Allowed: AGENT, CUSTOMER, SYSTEM, SUPERVISOR",
        )
    speaker = _SPEAKER_ALIASES[speaker_key]

    # 3. Event type normalization
    etype_key = req.event_type.strip().lower()
    if etype_key not in _EVENT_TYPE_ALIASES:
        raise EventValidationError(
            "INVALID_EVENT_TYPE",
            f"Unsupported event_type '{req.event_type}'",
        )
    event_type = _EVENT_TYPE_ALIASES[etype_key]

    # 4. Policy profile validation
    profile = req.policy_profile.strip().lower()
    if profile not in _VALID_PROFILES:
        raise EventValidationError(
            "INVALID_POLICY_PROFILE",
            f"Unsupported policy_profile '{req.policy_profile}'. Allowed: {sorted(_VALID_PROFILES)}",
        )

    # 5. Transcript normalization & PII masking
    normalized_text, truncated = normalize_transcript(req.transcript, settings.max_transcript_length)
    masked_text = mask_pii(normalized_text) if settings.pii_masking_enabled else normalized_text
    transcript_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()

    metadata = dict(req.metadata)
    if truncated:
        metadata["transcript_truncated"] = True
        metadata["original_transcript_chars"] = len(req.transcript)

    # 6. Deterministic payload hash for idempotency conflict detection
    canonical_payload = json.dumps(
        {
            "event_id": req.event_id,
            "call_id": req.call_id,
            "agent_id": req.agent_id,
            "session_id": req.session_id,
            "timestamp": req.timestamp.isoformat(),
            "speaker": speaker,
            "event_type": event_type,
            "transcript_hash": transcript_hash,
            "policy_profile": profile,
            "sequence_no": req.sequence_no,
        },
        sort_keys=True,
    )
    payload_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

    return NormalizedEvent(
        event_id=req.event_id,
        idempotency_key=req.idempotency_key,
        payload_hash=payload_hash,
        call_id=req.call_id,
        agent_id=req.agent_id,
        session_id=req.session_id,
        sequence_no=req.sequence_no,
        event_timestamp=req.timestamp,
        speaker=speaker,
        event_type=event_type,
        transcript_normalized=normalized_text,
        transcript_masked=masked_text,
        transcript_hash=transcript_hash,
        transcript_truncated=truncated,
        policy_profile=profile,
        metadata=metadata,
        is_synthetic_demo=req.is_synthetic_demo,
    )
