"""Tests for triage routing."""

import unittest

from claimsagent.models import (
    CoverageDecision,
    FraudAssessment,
    ReserveEstimate,
)
from claimsagent.triage import triage_claim


def _triage(**overrides):
    base = dict(
        coverage=CoverageDecision(
            covered=True, covered_amount=1800.0,
            deductible_applied=500.0, limit_applied=25000.0,
        ),
        fraud=FraudAssessment(risk_score=0),
        reserve=ReserveEstimate(low=500.0, high=1500.0, point=1000.0),
        completeness=1.0,
    )
    base.update(overrides)
    return triage_claim(**base)


class TestTriage(unittest.TestCase):
    def test_fast_track(self):
        decision = _triage()
        self.assertEqual(decision.route, "fast_track")

    def test_standard_mid_fraud(self):
        decision = _triage(fraud=FraudAssessment(risk_score=30))
        self.assertEqual(decision.route, "standard")

    def test_investigation_high_fraud(self):
        decision = _triage(fraud=FraudAssessment(risk_score=60))
        self.assertEqual(decision.route, "investigation")

    def test_siu_referral(self):
        decision = _triage(fraud=FraudAssessment(risk_score=85))
        self.assertEqual(decision.route, "siu_referral")

    def test_siu_boundary_84_is_investigation(self):
        decision = _triage(fraud=FraudAssessment(risk_score=84))
        self.assertEqual(decision.route, "investigation")

    def test_denied_on_coverage(self):
        decision = _triage(
            coverage=CoverageDecision(covered=False, reason="excluded")
        )
        self.assertEqual(decision.route, "denied")
        self.assertIn("excluded", decision.reasons[0])

    def test_investigation_on_abstention(self):
        decision = _triage(
            coverage=CoverageDecision(
                covered=None, insufficient_data=True, reason="no policy"
            )
        )
        self.assertEqual(decision.route, "investigation")

    def test_investigation_on_big_reserve(self):
        decision = _triage(
            reserve=ReserveEstimate(low=25000.0, high=100000.0, point=62500.0)
        )
        self.assertEqual(decision.route, "investigation")

    def test_investigation_on_low_completeness(self):
        decision = _triage(completeness=0.33)
        self.assertEqual(decision.route, "investigation")

    def test_fast_track_needs_completeness(self):
        decision = _triage(completeness=0.67)
        self.assertEqual(decision.route, "standard")

    def test_fast_track_reserve_ceiling(self):
        decision = _triage(
            reserve=ReserveEstimate(low=1500.0, high=6000.0, point=5001.0)
        )
        self.assertEqual(decision.route, "standard")


if __name__ == "__main__":
    unittest.main()
