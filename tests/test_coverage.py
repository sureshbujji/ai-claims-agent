"""Tests for coverage: policy lookup + rule-based determination."""

import unittest
from datetime import date, datetime, timezone

from claimsagent.coverage import determine_coverage
from claimsagent.models import Claim, ClaimBook, Policy


def _policy(**overrides) -> Policy:
    base = dict(
        policy_id="POL-AUTO-001",
        policyholder="Maya Chen",
        line="auto",
        coverage_limit=25000.0,
        deductible=500.0,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        exclusions=[],
        status="active",
    )
    base.update(overrides)
    return Policy(**base)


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


class TestCoverage(unittest.TestCase):
    def test_covered_basic(self):
        book = ClaimBook(policies=[_policy()], claims=[])
        decision = determine_coverage(_claim(), book)
        self.assertTrue(decision.covered)
        self.assertEqual(decision.covered_amount, 1800.0)
        self.assertEqual(decision.deductible_applied, 500.0)
        self.assertEqual(decision.limit_applied, 25000.0)
        self.assertFalse(decision.insufficient_data)

    def test_covered_amount_capped_at_limit(self):
        book = ClaimBook(policies=[_policy()], claims=[])
        decision = determine_coverage(_claim(claimed_amount=40000.0), book)
        self.assertTrue(decision.covered)
        self.assertEqual(decision.covered_amount, 25000.0)

    def test_missing_policy_abstains(self):
        book = ClaimBook(policies=[], claims=[])
        decision = determine_coverage(_claim(), book)
        self.assertIsNone(decision.covered)
        self.assertTrue(decision.insufficient_data)
        self.assertIn("POL-AUTO-001", decision.reason)

    def test_lapsed_policy_denied(self):
        book = ClaimBook(policies=[_policy(status="lapsed")], claims=[])
        decision = determine_coverage(_claim(), book)
        self.assertFalse(decision.covered)
        self.assertIn("lapsed", decision.reason)

    def test_loss_outside_period_denied(self):
        book = ClaimBook(policies=[_policy()], claims=[])
        claim = _claim(
            loss_date=datetime(2027, 2, 1, 10, 30, tzinfo=timezone.utc),
            reported_date=datetime(2027, 2, 2, 9, 0, tzinfo=timezone.utc),
        )
        decision = determine_coverage(claim, book)
        self.assertFalse(decision.covered)
        self.assertIn("outside", decision.reason)

    def test_flood_exclusion_cited(self):
        book = ClaimBook(policies=[_policy(exclusions=["flood"])], claims=[])
        claim = _claim(description="Flood water damaged the ground floor.")
        decision = determine_coverage(claim, book)
        self.assertFalse(decision.covered)
        self.assertEqual(decision.exclusion_cited, "flood")

    def test_exclusion_not_triggered_by_unrelated_text(self):
        book = ClaimBook(policies=[_policy(exclusions=["flood"])], claims=[])
        decision = determine_coverage(_claim(), book)
        self.assertTrue(decision.covered)

    def test_exclusion_in_document_text(self):
        from claimsagent.models import ClaimDocument

        book = ClaimBook(policies=[_policy(exclusions=["earthquake"])], claims=[])
        claim = _claim(description="Cracks in the foundation.")
        claim.documents = [
            ClaimDocument(
                doc_id="D1", claim_id="CLM-1", kind="photos_report",
                raw_text="Inspector notes: damage consistent with an earthquake.",
            )
        ]
        decision = determine_coverage(claim, book)
        self.assertFalse(decision.covered)
        self.assertEqual(decision.exclusion_cited, "earthquake")

    def test_wear_and_tear_exclusion(self):
        book = ClaimBook(policies=[_policy(exclusions=["wear_and_tear"])], claims=[])
        claim = _claim(description="Roof failed from gradual deterioration and rust.")
        decision = determine_coverage(claim, book)
        self.assertFalse(decision.covered)
        self.assertEqual(decision.exclusion_cited, "wear_and_tear")

    def test_provider_note_appended(self):
        book = ClaimBook(policies=[_policy()], claims=[])
        decision = determine_coverage(
            _claim(), book, provider_note="looks covered"
        )
        self.assertIn("looks covered", decision.reason)


if __name__ == "__main__":
    unittest.main()
