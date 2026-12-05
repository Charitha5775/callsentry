"""Compliance evaluation orchestrator combining deterministic and supplementary engines."""

from typing import Any, Dict, List

from callsentry.compliance.deterministic import evaluate_deterministic_rule
from callsentry.compliance.models import ComplianceRule, RuleFinding
from callsentry.compliance.semantic import evaluate_semantic_supplementary
from callsentry.config import get_settings


def evaluate_event_rules(
    transcript: str,
    speaker: str,
    policy_profile: str,
    metadata: Dict[str, Any],
    rules: List[ComplianceRule],
) -> List[RuleFinding]:
    """
    Evaluate an event against active rules.
    1. Deterministic enforcement executes first for all enabled rules.
    2. Supplementary semantic scoring runs only for categories not already matched deterministically,
       and cannot produce CONFIRMED or CRITICAL findings on its own.
    """
    if not transcript.strip():
        return []

    findings: List[RuleFinding] = []
    matched_categories: set[str] = set()

    for rule in rules:
        finding = evaluate_deterministic_rule(rule, transcript, speaker, metadata)
        if finding is not None:
            findings.append(finding)
            matched_categories.add(finding.category)

    settings = get_settings()
    if settings.semantic_evaluator_enabled:
        sem_findings = evaluate_semantic_supplementary(
            transcript=transcript,
            speaker=speaker,
            policy_profile=policy_profile,
            already_matched_categories=matched_categories,
            rules=rules,
        )
        findings.extend(sem_findings)

    return findings
