"""Tests for alerts: threshold rules, severity, persisted cooldowns."""

import unittest
from datetime import datetime, timezone

from claimsagent.alerts import AlertEngine, AlertRule, default_rules
from claimsagent.models import (
    Claim,
    ClaimAssessment,
    CoverageDecision,
    FraudAssessment,
    ReserveEstimate,
)


def _claim(**overrides) -> Claim:
    base = dict(
        claim_id="CLM-1",
        policy_id="POL-AUTO-001",
        claimant="Maya Chen",
        line="auto",
        loss_date=datetime(2026, 11, 3, 10, 30, tzinfo=timezone.utc),
        reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
        description="Rear-end collision.",
        claimed_amount=1800.0,
        damage_severity="minor",
    )
    base.update(overrides)
    return Claim(**base)


def _assessment(**overrides) -> ClaimAssessment:
    base = dict(
        claim_id="CLM-1",
        fraud=FraudAssessment(risk_score=0),
        coverage=CoverageDecision(
            covered=True, covered_amount=1800.0,
            deductible_applied=500.0, limit_applied=25000.0,
        ),
        reserve=ReserveEstimate(low=500.0, high=1500.0, point=1000.0),
    )
    base.update(overrides)
    return ClaimAssessment(**base)


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


class TestAlerts(unittest.TestCase):
    def test_default_rules(self):
        rules = default_rules()
        self.assertEqual({r.rule for r in rules},
                         {"fraud_score", "reserve_breach", "sla_aging"})

    def test_fraud_rule_fires(self):
        engine = AlertEngine(now=NOW)
        alerts = engine.evaluate(
            default_rules(),
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                fraud=FraudAssessment(risk_score=70))},
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, "fraud_score")
        self.assertEqual(alerts[0].severity, "high")

    def test_fraud_rule_below_threshold_quiet(self):
        engine = AlertEngine(now=NOW)
        alerts = engine.evaluate(
            default_rules(),
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                fraud=FraudAssessment(risk_score=59))},
        )
        self.assertEqual(alerts, [])

    def test_reserve_breach_fires(self):
        engine = AlertEngine(now=NOW)
        alerts = engine.evaluate(
            default_rules(),
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                reserve=ReserveEstimate(low=100000.0, high=300000.0, point=200000.0))},
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, "reserve_breach")

    def test_sla_aging_fires(self):
        engine = AlertEngine(now=NOW)
        old = _claim(
            reported_date=datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc),
            loss_date=datetime(2026, 9, 30, 10, 30, tzinfo=timezone.utc),
        )
        alerts = engine.evaluate(
            default_rules(), claims=[old],
            assessments={"CLM-1": _assessment()},
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].rule, "sla_aging")
        self.assertEqual(alerts[0].severity, "medium")

    def test_sla_aging_high_at_double_threshold(self):
        engine = AlertEngine(now=NOW)
        old = _claim(
            reported_date=datetime(2026, 9, 1, 9, 0, tzinfo=timezone.utc),
            loss_date=datetime(2026, 8, 30, 10, 30, tzinfo=timezone.utc),
        )
        alerts = engine.evaluate(
            default_rules(), claims=[old],
            assessments={"CLM-1": _assessment()},
        )
        self.assertEqual(alerts[0].severity, "high")

    def test_settled_claims_skip_sla(self):
        engine = AlertEngine(now=NOW)
        old = _claim(
            status="settled",
            reported_date=datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc),
            loss_date=datetime(2026, 9, 30, 10, 30, tzinfo=timezone.utc),
        )
        alerts = engine.evaluate(
            default_rules(), claims=[old],
            assessments={"CLM-1": _assessment()},
        )
        self.assertEqual(alerts, [])

    def test_cooldown_suppresses_refire(self):
        engine = AlertEngine(now=NOW)
        kwargs = dict(
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                fraud=FraudAssessment(risk_score=70))},
        )
        first = engine.evaluate(default_rules(), **kwargs)
        second = engine.evaluate(default_rules(), **kwargs)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_cooldowns_round_trip(self):
        engine = AlertEngine(now=NOW)
        engine.evaluate(
            default_rules(),
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                fraud=FraudAssessment(risk_score=70))},
        )
        restored = AlertEngine(
            cooldown_minutes=60,
            cooldowns=engine.cooldowns_to_dict(),
            now=NOW,
        )
        again = restored.evaluate(
            default_rules(),
            claims=[_claim()],
            assessments={"CLM-1": _assessment(
                fraud=FraudAssessment(risk_score=70))},
        )
        self.assertEqual(again, [])

    def test_rule_round_trip(self):
        rule = AlertRule(rule="fraud_score", threshold=60.0, severity="high")
        self.assertEqual(AlertRule.from_dict(rule.to_dict()), rule)


if __name__ == "__main__":
    unittest.main()
