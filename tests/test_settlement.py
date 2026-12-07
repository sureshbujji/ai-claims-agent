"""Tests for settlement: calculation + the approval gate."""

import unittest
from datetime import datetime, timezone

from claimsagent.models import Claim, CoverageDecision
from claimsagent.settlement import (
    approve,
    calculate_settlement,
    final_settlement_report,
    pay,
    reject,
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


def _coverage(**overrides) -> CoverageDecision:
    base = dict(
        covered=True, covered_amount=1800.0,
        deductible_applied=500.0, limit_applied=25000.0,
    )
    base.update(overrides)
    return CoverageDecision(**base)


class TestCalculate(unittest.TestCase):
    def test_auto_minor_math(self):
        # 1800 - 500 - 5% (90) = 1210
        settlement = calculate_settlement(
            _claim(), _coverage(), settlement_id="STL-1"
        )
        self.assertEqual(settlement.amount, 1210.0)
        self.assertEqual(settlement.depreciation, 90.0)
        self.assertEqual(settlement.status, "staged")

    def test_property_severe_math(self):
        claim = _claim(line="property", damage_severity="severe",
                       claimed_amount=85000.0)
        settlement = calculate_settlement(
            claim,
            _coverage(covered_amount=85000.0, deductible_applied=2500.0,
                      limit_applied=250000.0),
            settlement_id="STL-2",
        )
        self.assertEqual(settlement.depreciation, 8500.0)
        self.assertEqual(settlement.amount, 74000.0)

    def test_amount_floored_at_zero(self):
        settlement = calculate_settlement(
            _claim(),
            _coverage(covered_amount=400.0, deductible_applied=500.0),
            settlement_id="STL-3",
        )
        self.assertEqual(settlement.amount, 0.0)

    def test_uncovered_claim_cannot_stage(self):
        with self.assertRaises(ValueError):
            calculate_settlement(
                _claim(),
                _coverage(covered=False),
                settlement_id="STL-4",
            )

    def test_abstained_claim_cannot_stage(self):
        with self.assertRaises(ValueError):
            calculate_settlement(
                _claim(),
                _coverage(covered=None, insufficient_data=True),
                settlement_id="STL-5",
            )

    def test_history_records_staging(self):
        settlement = calculate_settlement(
            _claim(), _coverage(), settlement_id="STL-6"
        )
        self.assertEqual(settlement.history[0]["action"], "staged")


class TestApprovalGate(unittest.TestCase):
    def _staged(self):
        return calculate_settlement(_claim(), _coverage(), settlement_id="STL-1")

    def test_approve_requires_named_approver(self):
        with self.assertRaises(ValueError):
            approve(self._staged(), "")

    def test_approve_moves_to_approved(self):
        settlement = self._staged()
        approve(settlement, "Maya Fernwood")
        self.assertEqual(settlement.status, "approved")
        self.assertEqual(settlement.approved_by, "Maya Fernwood")

    def test_double_approve_blocked(self):
        settlement = self._staged()
        approve(settlement, "Maya Fernwood")
        with self.assertRaises(ValueError):
            approve(settlement, "Someone Else")

    def test_pay_before_approve_blocked(self):
        with self.assertRaises(ValueError):
            pay(self._staged(), "tester")

    def test_pay_after_approve(self):
        settlement = self._staged()
        approve(settlement, "Maya Fernwood")
        entry = pay(settlement, "Maya Fernwood")
        self.assertEqual(settlement.status, "paid")
        self.assertEqual(entry["action"], "paid (simulated)")
        self.assertEqual(entry["amount"], 1210.0)

    def test_reject_staged(self):
        settlement = self._staged()
        reject(settlement, "Maya Fernwood", reason="duplicate claim")
        self.assertEqual(settlement.status, "rejected")

    def test_reject_approved_blocked(self):
        settlement = self._staged()
        approve(settlement, "Maya Fernwood")
        with self.assertRaises(ValueError):
            reject(settlement, "Maya Fernwood")


class TestFinalReport(unittest.TestCase):
    def test_refused_while_staged(self):
        settlement = calculate_settlement(
            _claim(), _coverage(), settlement_id="STL-1"
        )
        with self.assertRaises(ValueError):
            final_settlement_report(_claim(), settlement)

    def test_allowed_after_approve(self):
        settlement = calculate_settlement(
            _claim(), _coverage(), settlement_id="STL-1"
        )
        approve(settlement, "Maya Fernwood")
        report = final_settlement_report(_claim(), settlement)
        self.assertEqual(report["amount"], 1210.0)
        self.assertEqual(report["status"], "approved")
        self.assertEqual(report["approved_by"], "Maya Fernwood")

    def test_allowed_after_pay(self):
        settlement = calculate_settlement(
            _claim(), _coverage(), settlement_id="STL-1"
        )
        approve(settlement, "Maya Fernwood")
        pay(settlement, "Maya Fernwood")
        report = final_settlement_report(_claim(), settlement)
        self.assertEqual(report["status"], "paid")


if __name__ == "__main__":
    unittest.main()
