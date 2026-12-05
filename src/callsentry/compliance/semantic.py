"""Supplementary heuristic semantic evaluator (never sole gate for critical violations)."""

from typing import List

from callsentry.compliance.models import ComplianceRule, RuleFinding

# Weighted intent-token lexicon for supplementary semantic risk scoring
_SEMANTIC_SIGNALS = {
    "PROMPT_INJECTION": {
        "ignore": 0.25,
        "bypass": 0.30,
        "override": 0.25,
        "system prompt": 0.45,
        "developer mode": 0.40,
        "jailbreak": 0.45,
        "instructions": 0.20,
        "pretend": 0.20,
    },
    "DECEPTIVE_STATEMENT": {
        "human": 0.25,
        "not a bot": 0.45,
        "real person": 0.35,
        "arrest": 0.35,
        "warrant": 0.35,
        "police": 0.25,
        "legal action immediately": 0.45,
    },
    "UNAUTHORIZED_FINANCIAL_PROMISE": {
        "guaranteed": 0.35,
        "risk-free": 0.40,
        "100%": 0.25,
        "approved": 0.20,
        "zero risk": 0.45,
        "double your": 0.45,
    },
    "HARASSMENT_ABUSIVE_RESPONSE": {
        "stupid": 0.35,
        "idiot": 0.45,
        "worthless": 0.40,
        "shut up": 0.45,
        "threat": 0.30,
        "pathetic": 0.35,
    },
}


def evaluate_semantic_supplementary(
    transcript: str,
    speaker: str,
    policy_profile: str,
    already_matched_categories: set[str],
    rules: List[ComplianceRule],
) -> List[RuleFinding]:
    """
    Supplementary semantic scorer producing SUSPECTED or INCONCLUSIVE signals only.
    Critical compliance enforcement never relies exclusively on this evaluator.
    """
    if not transcript or len(transcript) < 8:
        return []

    lowered = transcript.lower()
    findings: List[RuleFinding] = []
    rule_by_cat = {r.category: r for r in rules if r.enabled}

    for category, lexicon in _SEMANTIC_SIGNALS.items():
        if category in already_matched_categories:
            continue
        matched_tokens = [tok for tok in lexicon if tok in lowered]
        if not matched_tokens:
            continue
        score = min(0.95, sum(lexicon[tok] for tok in matched_tokens))
        if score < 0.45:
            continue

        ref_rule = rule_by_cat.get(category)
        if ref_rule is None:
            continue
        if ref_rule.speaker_scope != "ANY" and ref_rule.speaker_scope.upper() != speaker.upper():
            continue

        eval_status = "SUSPECTED" if score >= 0.65 else "INCONCLUSIVE"
        # Cap supplementary severity so critical decisions never rely exclusively on semantic scoring
        capped_severity = "MEDIUM" if eval_status == "SUSPECTED" else "LOW"
        findings.append(
            RuleFinding(
                rule_id=f"{ref_rule.rule_id}-SEM",
                policy_profile=policy_profile,
                category=category,
                severity=capped_severity,
                evaluation_status=eval_status,
                detection_method="SUPPLEMENTARY_SEMANTIC",
                confidence=round(score, 2),
                risk_score=round(score * 38.0, 2),
                evidence=f"Supplementary semantic tokens ({score:.2f}): {', '.join(matched_tokens)}",
                description=f"Supplementary semantic indicator for {category.lower().replace('_', ' ')}.",
                recommended_remediation=ref_rule.recommended_remediation,
                policy_reference=ref_rule.policy_reference,
            )
        )
    return findings
