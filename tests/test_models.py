"""Tests for models: JSON round trips and lookups."""

import unittest
from datetime import date, datetime, timezone

from claimsagent.models import (
    Alert,
    Claim,
    ClaimAssessment,
    ClaimBook,
    ClaimDocument,
    CoverageDecision,
    FraudAssessment,
    FraudSignal,
    Policy,
    ReserveEstimate,
    Settlement,
    TriageDecision,
)


def _policy() -> Policy:
    return Policy(
        policy_id="POL-AUTO-001",
        policyholder="Maya Chen",
        line="auto",
        coverage_limit=25000.0,
        deductible=500.0,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        exclusions=["flood"],
    )


def _claim() -> Claim:
    return Claim(
        claim_id="CLM-0001",
        policy_id="POL-AUTO-001",
        claimant="Maya Chen",
        line="auto",
        loss_date=datetime(2026, 11, 3, 10, 30, tzinfo=timezone.utc),
        reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
        description="Rear-end collision.",
        claimed_amount=1800.0,
        damage_severity="minor",
        documents=[
            ClaimDocument(doc_id="D1", claim_id="CLM-0001", kind="invoice",
                          raw_text="Invoice $1,800.00")
        ],
    )


class TestModels(unittest.TestCase):
    def test_policy_covers_date(self):
        policy = _policy()
        self.assertTrue(policy.covers_date(date(2026, 6, 1)))
        self.assertFalse(policy.covers_date(date(2027, 1, 1)))
        self.assertTrue(policy.covers_date(date(2026, 1, 1)))
        self.assertTrue(policy.covers_date(date(2026, 12, 31)))

    def test_policy_round_trip(self):
        policy = _policy()
        restored = Policy.from_dict(policy.to_dict())
        self.assertEqual(restored, policy)

    def test_claim_round_trip(self):
        claim = _claim()
        restored = Claim.from_dict(claim.to_dict())
        self.assertEqual(restored, claim)
        self.assertEqual(restored.documents[0].kind, "invoice")

    def test_book_lookups(self):
        book = ClaimBook(policies=[_policy()], claims=[_claim()])
        self.assertIsNotNone(book.policy_by_id("POL-AUTO-001"))
        self.assertIsNone(book.policy_by_id("POL-NOPE"))
        self.assertIsNotNone(book.claim_by_id("CLM-0001"))
        self.assertIsNone(book.claim_by_id("CLM-NOPE"))

    def test_book_round_trip(self):
        book = ClaimBook(policies=[_policy()], claims=[_claim()], book_id="b1")
        restored = ClaimBook.from_dict(book.to_dict())
        self.assertEqual(restored.book_id, "b1")
        self.assertEqual(len(restored.policies), 1)
        self.assertEqual(len(restored.claims), 1)

    def test_coverage_decision_defaults(self):
        decision = CoverageDecision(covered=True, covered_amount=1800.0)
        self.assertFalse(decision.insufficient_data)
        self.assertIsNone(decision.exclusion_cited)

    def test_fraud_assessment_round_trip(self):
        assessment = FraudAssessment(
            risk_score=70,
            signals=[FraudSignal(code="velocity", detail="3 claims", points=25)],
        )
        restored = FraudAssessment.from_dict(assessment.to_dict())
        self.assertEqual(restored, assessment)

    def test_reserve_round_trip(self):
        reserve = ReserveEstimate(
            low=500.0, high=1500.0, point=1000.0,
            basis="severity range", analog_claim_ids=["CLM-1"],
        )
        self.assertEqual(ReserveEstimate.from_dict(reserve.to_dict()), reserve)

    def test_settlement_defaults_staged(self):
        settlement = Settlement(
            settlement_id="STL-1", claim_id="CLM-0001",
            covered_amount=1800.0, deductible=500.0,
            depreciation=90.0, amount=1210.0,
        )
        self.assertEqual(settlement.status, "staged")
        self.assertIsNone(settlement.approved_by)
        self.assertEqual(Settlement.from_dict(settlement.to_dict()), settlement)

    def test_claim_assessment_round_trip(self):
        assessment = ClaimAssessment(
            claim_id="CLM-0001",
            completeness=1.0,
            coverage=CoverageDecision(covered=True, covered_amount=1800.0),
            fraud=FraudAssessment(risk_score=0),
            reserve=ReserveEstimate(low=500.0, high=1500.0, point=1000.0),
            triage=TriageDecision(route="fast_track", reasons=["clean"]),
            settlement_id="STL-CLM-0001",
        )
        restored = ClaimAssessment.from_dict(assessment.to_dict())
        self.assertEqual(restored, assessment)

    def test_alert_round_trip(self):
        alert = Alert(
            alert_id="AL-0001", rule="fraud_score", severity="high",
            message="fraud 70", claim_id="CLM-0001",
            fired_at="2026-11-27T00:00:00+00:00",
        )
        self.assertEqual(Alert.from_dict(alert.to_dict()), alert)


if __name__ == "__main__":
    unittest.main()
