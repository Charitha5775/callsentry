"""Call lifecycle finite state machine (FSM) enforcing valid state transitions."""

from typing import Dict, Set

# Valid lifecycle states
VALID_CALL_STATES: Set[str] = {
    "INITIATED",
    "ACTIVE",
    "ESCALATED",
    "COMPLETED",
    "TERMINATED",
}

# Allowed deterministic transitions:
# Once ESCALATED, a call cannot silently downgrade back to INITIATED or ACTIVE.
# Once COMPLETED or TERMINATED, a call cannot regress to INITIATED or ACTIVE;
# however, a late critical violation can transition it to ESCALATED for compliance review.
ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
    "INITIATED": {"INITIATED", "ACTIVE", "ESCALATED", "COMPLETED", "TERMINATED"},
    "ACTIVE": {"ACTIVE", "ESCALATED", "COMPLETED", "TERMINATED"},
    "ESCALATED": {"ESCALATED", "COMPLETED", "TERMINATED"},
    "COMPLETED": {"COMPLETED", "ESCALATED"},
    "TERMINATED": {"TERMINATED", "ESCALATED"},
}


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts an illegal call lifecycle transition."""


def compute_next_call_state(
    current_status: str,
    event_type: str,
    has_critical_or_high_breach: bool,
    out_of_order: bool = False,
) -> str:
    """Compute next call status obeying FSM transition rules."""
    if current_status not in VALID_CALL_STATES:
        raise InvalidStateTransitionError(f"Unknown current call status: {current_status}")

    # Determine target state from event semantics
    if has_critical_or_high_breach:
        target = "ESCALATED"
    elif event_type == "CALL_ENDED":
        target = "ESCALATED" if current_status == "ESCALATED" else "COMPLETED"
    elif event_type == "CALL_STARTED":
        # Out-of-order CALL_STARTED on an already ACTIVE/COMPLETED/ESCALATED call stays in current state
        if current_status in {"ACTIVE", "ESCALATED", "COMPLETED", "TERMINATED"}:
            target = current_status
        else:
            target = "INITIATED"
    else:
        # UTTERANCE, TOOL_CALL, TRANSFER, HEARTBEAT
        if current_status in {"COMPLETED", "TERMINATED"} and out_of_order:
            # Late event on a closed call keeps closed status unless escalated above
            target = current_status
        elif current_status == "ESCALATED":
            target = "ESCALATED"
        elif current_status == "INITIATED":
            target = "ACTIVE"
        else:
            target = current_status

    validate_transition(current_status, target)
    return target


def validate_transition(from_status: str, to_status: str) -> None:
    """Assert that transitioning from `from_status` to `to_status` is legal."""
    if from_status not in VALID_CALL_STATES or to_status not in VALID_CALL_STATES:
        raise InvalidStateTransitionError(f"Invalid call state: {from_status} -> {to_status}")
    allowed = ALLOWED_TRANSITIONS[from_status]
    if to_status not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal call state transition: {from_status} -> {to_status} (allowed: {sorted(allowed)})"
        )
