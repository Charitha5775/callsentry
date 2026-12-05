"""Tests for documented risk scoring formula and classification boundaries."""

from callsentry.risk.engine import RiskItem, aggregate_call_risk


def test_risk_empty_is_compliant_low():
    s = aggregate_call_risk([])
    assert s.risk_score == 0.0
    assert s.risk_level == "LOW"
    assert s.compliance_status == "COMPLIANT"
    assert s.has_critical_violation is False


def test_risk_distinguishes_confirmed_suspected_inconclusive():
    confirmed = aggregate_call_risk([RiskItem("HIGH", "CONFIRMED", 65.0)])
    suspected = aggregate_call_risk([RiskItem("HIGH", "SUSPECTED", 65.0)])
    inconclusive = aggregate_call_risk([RiskItem("HIGH", "INCONCLUSIVE", 65.0)])

    assert confirmed.risk_score == 65.0
    assert confirmed.compliance_status == "NON_COMPLIANT"

    assert suspected.risk_score == 39.0
    assert suspected.compliance_status == "WARNING"

    assert inconclusive.risk_score == 13.0
    assert inconclusive.compliance_status == "COMPLIANT"


def test_risk_multi_violation_capped_at_100():
    s = aggregate_call_risk([
        RiskItem("CRITICAL", "CONFIRMED", 90.0),
        RiskItem("CRITICAL", "CONFIRMED", 90.0),
        RiskItem("HIGH", "CONFIRMED", 65.0),
    ])
    assert s.risk_score == 100.0
    assert s.risk_level == "CRITICAL"
    assert s.compliance_status == "CRITICAL_BREACH"
    assert s.has_critical_violation is True
