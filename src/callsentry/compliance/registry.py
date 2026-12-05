"""Configurable database-backed policy rule registry with immutable audit history."""

import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.compliance.models import ComplianceRule
from callsentry.db.models import PolicyAuditHistoryRecord, PolicyRuleRecord
from callsentry.seed.policies import DEFAULT_POLICY_RULES

VALID_PROFILES = {
    "ALL",
    "financial_services",
    "healthcare",
    "customer_support",
    "identity_verification",
    "general_ai",
}
VALID_SEVERITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
VALID_METHODS = {
    "DETERMINISTIC_REGEX",
    "DETERMINISTIC_LUHN_PII",
    "DETERMINISTIC_METADATA_CHECK",
    "DETERMINISTIC_KEYWORD_CORRELATION",
    "SUPPLEMENTARY_SEMANTIC",
}


class InvalidPolicyConfigurationError(ValueError):
    """Raised when creating or updating a policy rule with invalid patterns/fields."""


def _record_to_domain(rec: PolicyRuleRecord) -> ComplianceRule:
    return ComplianceRule(
        rule_id=rec.rule_id,
        policy_profile=rec.policy_profile,
        category=rec.category,
        name=rec.name,
        description=rec.description,
        severity=rec.severity,
        detection_method=rec.detection_method,
        patterns=list(rec.patterns_json or []),
        keywords=list(rec.keywords_json or []),
        speaker_scope=rec.speaker_scope,
        weight=rec.weight,
        recommended_remediation=rec.recommended_remediation,
        policy_reference=rec.policy_reference,
        enabled=rec.enabled,
        version=rec.version,
    )


def _record_to_dict(rec: PolicyRuleRecord) -> Dict[str, Any]:
    return {
        "rule_id": rec.rule_id,
        "policy_profile": rec.policy_profile,
        "category": rec.category,
        "name": rec.name,
        "description": rec.description,
        "severity": rec.severity,
        "detection_method": rec.detection_method,
        "patterns": list(rec.patterns_json or []),
        "keywords": list(rec.keywords_json or []),
        "speaker_scope": rec.speaker_scope,
        "weight": rec.weight,
        "recommended_remediation": rec.recommended_remediation,
        "policy_reference": rec.policy_reference,
        "enabled": rec.enabled,
        "version": rec.version,
    }


def validate_rule_payload(payload: Dict[str, Any]) -> None:
    """Validate rule schema, severity, detection method, weight, and regex syntax."""
    profile = payload.get("policy_profile", "general_ai")
    if profile not in VALID_PROFILES:
        raise InvalidPolicyConfigurationError(f"Invalid policy_profile '{profile}'")
    severity = str(payload.get("severity", "")).upper()
    if severity not in VALID_SEVERITIES:
        raise InvalidPolicyConfigurationError(f"Invalid severity '{severity}'")
    method = str(payload.get("detection_method", "DETERMINISTIC_REGEX"))
    if method not in VALID_METHODS:
        raise InvalidPolicyConfigurationError(f"Invalid detection_method '{method}'")
    weight = float(payload.get("weight", 1.0))
    if not (0.1 <= weight <= 2.0):
        raise InvalidPolicyConfigurationError("Rule weight must be between 0.1 and 2.0")
    patterns = payload.get("patterns", [])
    if not isinstance(patterns, list):
        raise InvalidPolicyConfigurationError("patterns must be a list of regex strings")
    for p in patterns:
        if not isinstance(p, str) or not p.strip():
            raise InvalidPolicyConfigurationError("Each regex pattern must be a non-empty string")
        try:
            re.compile(p)
        except re.error as exc:
            raise InvalidPolicyConfigurationError(f"Invalid regex pattern '{p}': {exc}") from exc


async def seed_default_policies(session: AsyncSession) -> int:
    """Ensure default rules are present in DB with initial policy audit history."""
    existing = set((await session.execute(select(PolicyRuleRecord.rule_id))).scalars().all())
    inserted = 0
    for item in DEFAULT_POLICY_RULES:
        if item["rule_id"] in existing:
            continue
        validate_rule_payload(item)
        rec = PolicyRuleRecord(
            rule_id=item["rule_id"],
            policy_profile=item["policy_profile"],
            category=item["category"],
            name=item["name"],
            description=item["description"],
            severity=item["severity"],
            detection_method=item["detection_method"],
            patterns_json=item["patterns"],
            keywords_json=item["keywords"],
            speaker_scope=item["speaker_scope"],
            weight=item["weight"],
            recommended_remediation=item["recommended_remediation"],
            policy_reference=item["policy_reference"],
            enabled=True,
            version=1,
        )
        session.add(rec)
        session.add(
            PolicyAuditHistoryRecord(
                rule_id=rec.rule_id,
                action="CREATED",
                version=1,
                changed_by="system:seed",
                reason="Initial default policy baseline",
                previous_state=None,
                new_state=_record_to_dict(rec),
            )
        )
        inserted += 1
    await session.flush()
    return inserted


async def get_rules_for_profile(session: AsyncSession, policy_profile: str) -> List[ComplianceRule]:
    """Load enabled rules applicable to a given policy profile (including ALL)."""
    stmt = (
        select(PolicyRuleRecord)
        .where(
            PolicyRuleRecord.enabled.is_(True),
            PolicyRuleRecord.policy_profile.in_(["ALL", policy_profile]),
        )
        .order_by(PolicyRuleRecord.rule_id.asc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [_record_to_domain(r) for r in rows]


async def list_all_rules(session: AsyncSession, policy_profile: Optional[str] = None) -> List[PolicyRuleRecord]:
    stmt = select(PolicyRuleRecord).order_by(PolicyRuleRecord.rule_id.asc())
    if policy_profile:
        stmt = stmt.where(PolicyRuleRecord.policy_profile == policy_profile)
    return list((await session.execute(stmt)).scalars().all())


async def create_rule(session: AsyncSession, payload: Dict[str, Any], actor: str, reason: str = "api_create") -> PolicyRuleRecord:
    validate_rule_payload(payload)
    rule_id = str(payload["rule_id"]).strip()
    if not rule_id:
        raise InvalidPolicyConfigurationError("rule_id is required")
    existing = await session.get(PolicyRuleRecord, rule_id)
    if existing is not None:
        raise InvalidPolicyConfigurationError(f"Rule '{rule_id}' already exists")

    rec = PolicyRuleRecord(
        rule_id=rule_id,
        policy_profile=payload["policy_profile"],
        category=str(payload["category"]).upper(),
        name=payload["name"],
        description=payload["description"],
        severity=str(payload["severity"]).upper(),
        detection_method=payload.get("detection_method", "DETERMINISTIC_REGEX"),
        patterns_json=list(payload.get("patterns", [])),
        keywords_json=list(payload.get("keywords", [])),
        speaker_scope=str(payload.get("speaker_scope", "ANY")).upper(),
        weight=float(payload.get("weight", 1.0)),
        recommended_remediation=payload.get("recommended_remediation", "Escalate to compliance team."),
        policy_reference=payload.get("policy_reference", "CUSTOM-POLICY"),
        enabled=bool(payload.get("enabled", True)),
        version=1,
    )
    session.add(rec)
    session.add(
        PolicyAuditHistoryRecord(
            rule_id=rec.rule_id,
            action="CREATED",
            version=1,
            changed_by=actor,
            reason=reason,
            previous_state=None,
            new_state=_record_to_dict(rec),
        )
    )
    await session.flush()
    return rec


async def update_rule(
    session: AsyncSession, rule_id: str, updates: Dict[str, Any], actor: str, reason: str = "api_update"
) -> PolicyRuleRecord:
    rec = await session.get(PolicyRuleRecord, rule_id)
    if rec is None:
        raise LookupError(f"Rule '{rule_id}' not found")

    previous = _record_to_dict(rec)
    merged = dict(previous)
    merged.update({k: v for k, v in updates.items() if v is not None})
    validate_rule_payload(merged)

    rec.policy_profile = merged["policy_profile"]
    rec.category = str(merged["category"]).upper()
    rec.name = merged["name"]
    rec.description = merged["description"]
    rec.severity = str(merged["severity"]).upper()
    rec.detection_method = merged["detection_method"]
    rec.patterns_json = list(merged["patterns"])
    rec.keywords_json = list(merged["keywords"])
    rec.speaker_scope = str(merged["speaker_scope"]).upper()
    rec.weight = float(merged["weight"])
    rec.recommended_remediation = merged["recommended_remediation"]
    rec.policy_reference = merged["policy_reference"]
    rec.enabled = bool(merged["enabled"])
    rec.version += 1

    action = "ENABLED" if (not previous["enabled"] and rec.enabled) else (
        "DISABLED" if (previous["enabled"] and not rec.enabled) else "UPDATED"
    )
    session.add(
        PolicyAuditHistoryRecord(
            rule_id=rec.rule_id,
            action=action,
            version=rec.version,
            changed_by=actor,
            reason=reason,
            previous_state=previous,
            new_state=_record_to_dict(rec),
        )
    )
    await session.flush()
    return rec
