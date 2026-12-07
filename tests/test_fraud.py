"""Tests for fraud: rule-based red-flag scoring."""

import unittest
from datetime import datetime, timezone

from claimsagent.documents import process_document
from claimsagent.fraud import score_claim
from claimsagent.models import Claim, ClaimDocument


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
        location="Fremont, CA",
        contact_phone="510-555-0142",
    )
    base.update(overrides)
    return Claim(**base)


def _invoice_doc(doc_id, claim_id, vendor, amount, extra=""):
    doc = ClaimDocument(
        doc_id=doc_id, claim_id=claim_id, kind="invoice",
        raw_text=f"Invoice\nVendor: {vendor}\nAmount due ${amount:,.2f}\n{extra}",
    )
    return process_document(doc)


def _codes(assessment):
    return {s.code for s in assessment.signals}


class TestFraud(unittest.TestCase):
    def test_clean_claim_scores_zero(self):
        result = score_claim(_claim(), claims=[_claim()], completeness=1.0)
        self.assertEqual(result.risk_score, 0)
        self.assertEqual(result.signals, [])

    def test_duplicate_billing(self):
        c1 = _claim(claim_id="CLM-1")
        c1.documents = [_invoice_doc("D1", "CLM-1", "Harbor Auto Body", 2450.0)]
        c2 = _claim(claim_id="CLM-2", claimant="Other Person",
                    loss_date=datetime(2026, 11, 5, 10, 30, tzinfo=timezone.utc),
                    reported_date=datetime(2026, 11, 6, 9, 0, tzinfo=timezone.utc))
        c2.documents = [_invoice_doc("D2", "CLM-2", "Harbor Auto Body", 2450.0)]
        result = score_claim(c1, claims=[c1, c2], completeness=1.0)
        self.assertIn("duplicate_billing", _codes(result))
        self.assertEqual(result.risk_score, 35)

    def test_duplicate_billing_needs_same_amount(self):
        c1 = _claim(claim_id="CLM-1")
        c1.documents = [_invoice_doc("D1", "CLM-1", "Harbor Auto Body", 2450.0)]
        c2 = _claim(claim_id="CLM-2", claimant="Other Person")
        c2.documents = [_invoice_doc("D2", "CLM-2", "Harbor Auto Body", 2600.0)]
        result = score_claim(c1, claims=[c1, c2], completeness=1.0)
        self.assertNotIn("duplicate_billing", _codes(result))

    def test_timeline_inconsistency(self):
        claim = _claim()
        doc = ClaimDocument(
            doc_id="D1", claim_id="CLM-1", kind="repair_estimate",
            raw_text="Repair estimate dated 2026-10-01\nLabor $500.00",
        )
        claim.documents = [process_document(doc)]
        result = score_claim(claim, claims=[claim], completeness=1.0)
        self.assertIn("timeline_inconsistency", _codes(result))
        self.assertEqual(result.risk_score, 25)

    def test_velocity(self):
        claims = [
            _claim(claim_id=f"CLM-V{i}", claimant="Ravi Patel",
                   loss_date=datetime(2026, 11, d, 10, 30, tzinfo=timezone.utc),
                   reported_date=datetime(2026, 11, d + 1, 9, 0, tzinfo=timezone.utc))
            for i, d in enumerate((2, 10, 18), start=1)
        ]
        result = score_claim(claims[2], claims=claims, completeness=1.0)
        self.assertIn("velocity", _codes(result))
        # Only 2 claims in the window: no velocity signal.
        result2 = score_claim(claims[1], claims=claims[:2], completeness=1.0)
        self.assertNotIn("velocity", _codes(result2))

    def test_just_under_threshold(self):
        claim = _claim(claimed_amount=4950.0)
        result = score_claim(claim, claims=[claim], completeness=1.0)
        self.assertIn("just_under_threshold", _codes(result))
        self.assertEqual(result.risk_score, 15)

    def test_amount_on_threshold_not_flagged(self):
        claim = _claim(claimed_amount=5000.0)
        result = score_claim(claim, claims=[claim], completeness=1.0)
        self.assertNotIn("just_under_threshold", _codes(result))

    def test_shop_concentration(self):
        claims = []
        for i in range(1, 4):
            claim = _claim(
                claim_id=f"CLM-S{i}", claimant=f"Person {i}",
                loss_date=datetime(2026, 11, i, 10, 30, tzinfo=timezone.utc),
                reported_date=datetime(2026, 11, i + 1, 9, 0, tzinfo=timezone.utc),
                claimed_amount=1000.0 + i,
            )
            claim.documents = [
                _invoice_doc(f"D{i}", f"CLM-S{i}", "Harbor Auto Body", 1000.0 + i)
            ]
            claims.append(claim)
        result = score_claim(claims[0], claims=claims, completeness=1.0)
        self.assertIn("shop_concentration", _codes(result))
        self.assertEqual(result.risk_score, 20)

    def test_amount_spike(self):
        peers = [
            _claim(claim_id=f"CLM-P{i}", claimant=f"Peer {i}",
                   claimed_amount=1000.0)
            for i in range(1, 4)
        ]
        claim = _claim(claim_id="CLM-X", claimed_amount=5000.0)
        result = score_claim(claim, claims=peers + [claim], completeness=1.0)
        self.assertIn("amount_spike", _codes(result))
        self.assertEqual(result.risk_score, 20)

    def test_amount_spike_needs_three_peers(self):
        peers = [_claim(claim_id="CLM-P1", claimant="Peer 1", claimed_amount=100.0)]
        claim = _claim(claim_id="CLM-X", claimed_amount=5000.0)
        result = score_claim(claim, claims=peers + [claim], completeness=1.0)
        self.assertNotIn("amount_spike", _codes(result))

    def test_late_reporting(self):
        claim = _claim(
            loss_date=datetime(2026, 9, 20, 10, 30, tzinfo=timezone.utc),
            reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
        )
        result = score_claim(claim, claims=[claim], completeness=1.0)
        self.assertIn("late_reporting", _codes(result))

    def test_reporting_within_30_days_ok(self):
        claim = _claim(
            loss_date=datetime(2026, 10, 20, 10, 30, tzinfo=timezone.utc),
            reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
        )
        result = score_claim(claim, claims=[claim], completeness=1.0)
        self.assertNotIn("late_reporting", _codes(result))

    def test_low_completeness(self):
        result = score_claim(_claim(), claims=[_claim()], completeness=0.33)
        self.assertIn("low_completeness", _codes(result))
        self.assertEqual(result.risk_score, 10)

    def test_score_capped_at_100(self):
        claims = []
        for i in range(1, 4):
            claim = _claim(
                claim_id=f"CLM-C{i}", claimant="Cap Test",
                loss_date=datetime(2026, 11, i, 10, 30, tzinfo=timezone.utc),
                reported_date=datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc),
                claimed_amount=4950.0,
            )
            doc = ClaimDocument(
                doc_id=f"DC{i}", claim_id=f"CLM-C{i}", kind="invoice",
                raw_text="Invoice\nVendor: Harbor Auto Body\nDated 2026-01-05\n"
                "Amount due $4,950.00",
            )
            claim.documents = [process_document(doc)]
            claims.append(claim)
        for i in range(1, 4):
            claims.append(
                _claim(claim_id=f"CLM-P{i}", claimant=f"Peer {i}",
                       claimed_amount=1000.0)
            )
        result = score_claim(claims[2], claims=claims, completeness=0.2)
        self.assertEqual(result.risk_score, 100)
        self.assertEqual(len(result.signals), 8)


if __name__ == "__main__":
    unittest.main()
