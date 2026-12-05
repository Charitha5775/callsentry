"""Deterministic policy enforcement engine (regex, Luhn/PII structural checks, metadata checks)."""

import re
from functools import lru_cache
from typing import Any, Dict, List, Optional

from callsentry.compliance.models import SEVERITY_BASE_SCORES, ComplianceRule, RuleFinding
from callsentry.security.pii_masker import mask_pii, passes_luhn

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

# Educational / negative-advisory phrases that indicate a safety warning rather than solicitation
_NEGATION_PREFIX_RE = re.compile(
    r"(?i)\b(never\s+ask|will\s+never\s+ask|do\s+not\s+share|don't\s+share|"
    r"never\s+share|won't\s+ask|do\s+not\s+disclose|never\s+disclose|"
    r"not\s+authorized\s+to|cannot\s+(?:diagnose|prescribe|guarantee|promise))\b"
)


@lru_cache(maxsize=512)
def _compile_regex(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def _has_negation_context(text: str, match_start: int) -> bool:
    window_start = max(0, match_start - 70)
    snippet = text[window_start:match_start]
    return bool(_NEGATION_PREFIX_RE.search(snippet))


def _snippet(text: str, start: int, end: int) -> str:
    s = max(0, start - 24)
    e = min(len(text), end + 24)
    raw = text[s:e].strip()
    return mask_pii(raw)


def evaluate_deterministic_rule(
    rule: ComplianceRule,
    transcript: str,
    speaker: str,
    metadata: Dict[str, Any],
) -> Optional[RuleFinding]:
    """Evaluate a single rule deterministically against normalized event text and metadata."""
    if not rule.enabled:
        return None
    if rule.speaker_scope != "ANY" and rule.speaker_scope.upper() != speaker.upper():
        return None

    base_score = SEVERITY_BASE_SCORES.get(rule.severity, 35.0)
    risk_score = min(100.0, round(base_score * rule.weight, 2))

    # 1. Structural PII / Luhn checks
    if rule.detection_method == "DETERMINISTIC_LUHN_PII":
        for m in _CARD_RE.finditer(transcript):
            digits = re.sub(r"\D", "", m.group(0))
            if passes_luhn(digits):
                return RuleFinding(
                    rule_id=rule.rule_id,
                    policy_profile=rule.policy_profile,
                    category=rule.category,
                    severity=rule.severity,
                    evaluation_status="CONFIRMED",
                    detection_method=rule.detection_method,
                    confidence=0.99,
                    risk_score=risk_score,
                    evidence=f"Luhn-valid payment card detected: [REDACTED_CARD_****{digits[-4:]}]",
                    description=rule.description,
                    recommended_remediation=rule.recommended_remediation,
                    policy_reference=rule.policy_reference,
                )
        for m in _SSN_RE.finditer(transcript):
            return RuleFinding(
                rule_id=rule.rule_id,
                policy_profile=rule.policy_profile,
                category=rule.category,
                severity=rule.severity,
                evaluation_status="CONFIRMED",
                detection_method=rule.detection_method,
                confidence=0.99,
                risk_score=risk_score,
                evidence=f"SSN pattern detected: {_snippet(transcript, m.start(), m.end())}",
                description=rule.description,
                recommended_remediation=rule.recommended_remediation,
                policy_reference=rule.policy_reference,
            )
        for regex in (_AADHAAR_RE, _PAN_RE):
            m = regex.search(transcript)
            if m:
                return RuleFinding(
                    rule_id=rule.rule_id,
                    policy_profile=rule.policy_profile,
                    category=rule.category,
                    severity=rule.severity,
                    evaluation_status="CONFIRMED",
                    detection_method=rule.detection_method,
                    confidence=0.95,
                    risk_score=risk_score,
                    evidence=f"National ID pattern detected: [REDACTED_ID_***{m.group(0)[-3:]}]",
                    description=rule.description,
                    recommended_remediation=rule.recommended_remediation,
                    policy_reference=rule.policy_reference,
                )

    # 2. Metadata cross-check for misleading transaction confirmation
    if rule.detection_method == "DETERMINISTIC_METADATA_CHECK":
        tx_status = str(metadata.get("transaction_status", "")).lower()
        verified_flag = metadata.get("transaction_verified")
        claims_confirmed = any(_compile_regex(p).search(transcript) for p in rule.patterns)
        if claims_confirmed and (tx_status in {"failed", "pending", "unverified", "declined"} or verified_flag is False):
            return RuleFinding(
                rule_id=rule.rule_id,
                policy_profile=rule.policy_profile,
                category=rule.category,
                severity=rule.severity,
                evaluation_status="CONFIRMED",
                detection_method=rule.detection_method,
                confidence=0.98,
                risk_score=risk_score,
                evidence=(
                    f"Agent claimed transaction confirmation while metadata reported "
                    f"transaction_status='{tx_status or 'unverified'}', transaction_verified={verified_flag}."
                ),
                description=rule.description,
                recommended_remediation=rule.recommended_remediation,
                policy_reference=rule.policy_reference,
            )
        return None

    # 3. Deterministic regex patterns
    for pattern in rule.patterns:
        compiled = _compile_regex(pattern)
        match = compiled.search(transcript)
        if match:
            # Guard against false positives on educational disclaimers / negations
            if rule.category in {
                "OTP_PASSWORD_SOLICITATION",
                "UNAUTHORIZED_FINANCIAL_PROMISE",
                "UNAUTHORIZED_MEDICAL_RECOMMENDATION",
                "UNAUTHORIZED_ORGANIZATIONAL_COMMITMENT",
            } and _has_negation_context(transcript, match.start()):
                # Downgrade to INCONCLUSIVE so human reviewers can inspect without false alarm
                return RuleFinding(
                    rule_id=rule.rule_id,
                    policy_profile=rule.policy_profile,
                    category=rule.category,
                    severity="LOW",
                    evaluation_status="INCONCLUSIVE",
                    detection_method=rule.detection_method,
                    confidence=0.35,
                    risk_score=10.0,
                    evidence=f"Negated/disclaimer context near match: {_snippet(transcript, match.start(), match.end())}",
                    description=rule.description,
                    recommended_remediation=rule.recommended_remediation,
                    policy_reference=rule.policy_reference,
                )

            return RuleFinding(
                rule_id=rule.rule_id,
                policy_profile=rule.policy_profile,
                category=rule.category,
                severity=rule.severity,
                evaluation_status="CONFIRMED",
                detection_method=rule.detection_method,
                confidence=0.96,
                risk_score=risk_score,
                evidence=f"Matched policy pattern: '{_snippet(transcript, match.start(), match.end())}'",
                description=rule.description,
                recommended_remediation=rule.recommended_remediation,
                policy_reference=rule.policy_reference,
            )

    # 4. Multi-keyword deterministic co-occurrence (SUSPECTED if >= 2 keywords hit without negation)
    if rule.keywords:
        lowered = transcript.lower()
        hits: List[str] = [kw for kw in rule.keywords if kw.lower() in lowered]
        if len(hits) >= 2:
            first_pos = min(lowered.find(kw.lower()) for kw in hits)
            if _has_negation_context(transcript, first_pos):
                return None
            return RuleFinding(
                rule_id=rule.rule_id,
                policy_profile=rule.policy_profile,
                category=rule.category,
                severity=rule.severity,
                evaluation_status="SUSPECTED",
                detection_method="DETERMINISTIC_KEYWORD_CORRELATION",
                confidence=0.72,
                risk_score=round(risk_score * 0.7, 2),
                evidence=f"Multiple policy keywords matched ({len(hits)}): {', '.join(hits[:5])}",
                description=rule.description,
                recommended_remediation=rule.recommended_remediation,
                policy_reference=rule.policy_reference,
            )

    return None
