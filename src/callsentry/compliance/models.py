"""Domain models for compliance rules and evaluation findings."""

from dataclasses import dataclass, field
from typing import List


SEVERITY_BASE_SCORES = {
    "LOW": 15.0,
    "MEDIUM": 35.0,
    "HIGH": 65.0,
    "CRITICAL": 90.0,
}


@dataclass(frozen=True)
class ComplianceRule:
    rule_id: str
    policy_profile: str
    category: str
    name: str
    description: str
    severity: str
    detection_method: str
    patterns: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    speaker_scope: str = "ANY"
    weight: float = 1.0
    recommended_remediation: str = ""
    policy_reference: str = ""
    enabled: bool = True
    version: int = 1


@dataclass(frozen=True)
class RuleFinding:
    rule_id: str
    policy_profile: str
    category: str
    severity: str
    evaluation_status: str  # CONFIRMED | SUSPECTED | INCONCLUSIVE
    detection_method: str
    confidence: float
    risk_score: float
    evidence: str
    description: str
    recommended_remediation: str
    policy_reference: str
