"""
Documented risk aggregation engine.

Disclaimer: CallSentry's numeric risk_score (0.0-100.0) is an operational triage index
derived from deterministic severity weights and evaluation-status multipliers. It is NOT
a statistically calibrated probability unless empirically calibrated on historical enforcement data.
"""

from dataclasses import dataclass
from typing import Iterable

from callsentry.config import get_settings

STATUS_MULTIPLIERS = {
    "CONFIRMED": 1.0,
    "SUSPECTED": 0.6,
    "INCONCLUSIVE": 0.2,
}


@dataclass(frozen=True)
class RiskItem:
    severity: str
    evaluation_status: str
    risk_score: float


@dataclass(frozen=True)
class CallRiskSummary:
    risk_score: float
    risk_level: str
    compliance_status: str
    has_critical_violation: bool
    formula_version: str = "v1.0-max-plus-diminishing-sum"


def aggregate_call_risk(items: Iterable[RiskItem]) -> CallRiskSummary:
    """
    Aggregate individual findings into a deterministic call-level risk score (0..100).

    Formula:
      effective_i = risk_score_i * STATUS_MULTIPLIERS[evaluation_status_i]
      aggregate = min(100.0, max(effective) + 0.25 * sum(remaining effective values))
    """
    settings = get_settings()
    item_list = list(items)
    if not item_list:
        return CallRiskSummary(
            risk_score=0.0,
            risk_level="LOW",
            compliance_status="COMPLIANT",
            has_critical_violation=False,
        )

    effective_scores = sorted(
        [
            min(100.0, max(0.0, item.risk_score) * STATUS_MULTIPLIERS.get(item.evaluation_status, 0.5))
            for item in item_list
        ],
        reverse=True,
    )
    aggregate = min(100.0, round(effective_scores[0] + 0.25 * sum(effective_scores[1:]), 2))

    has_confirmed_critical = any(
        i.evaluation_status == "CONFIRMED" and i.severity == "CRITICAL" for i in item_list
    )
    has_confirmed_high_or_med = any(
        i.evaluation_status == "CONFIRMED" and i.severity in {"HIGH", "MEDIUM"} for i in item_list
    )
    has_confirmed_low_or_suspected = any(
        (i.evaluation_status == "CONFIRMED" and i.severity == "LOW")
        or i.evaluation_status == "SUSPECTED"
        for i in item_list
    )

    if has_confirmed_critical or aggregate >= settings.risk_critical_threshold:
        risk_level = "CRITICAL"
    elif aggregate >= settings.risk_high_threshold:
        risk_level = "HIGH"
    elif aggregate >= 15.0:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    if has_confirmed_critical:
        compliance_status = "CRITICAL_BREACH"
    elif has_confirmed_high_or_med:
        compliance_status = "NON_COMPLIANT"
    elif has_confirmed_low_or_suspected:
        compliance_status = "WARNING"
    else:
        compliance_status = "COMPLIANT"

    return CallRiskSummary(
        risk_score=aggregate,
        risk_level=risk_level,
        compliance_status=compliance_status,
        has_critical_violation=has_confirmed_critical,
    )
