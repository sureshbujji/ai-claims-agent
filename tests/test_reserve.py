"""Tests for reserve: severity ranges + analog medians."""

import unittest
from datetime import datetime, timezone

from claimsagent.models import Claim, CoverageDecision
from claimsagent.reserve import RANGES, estimate_reserve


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


class TestReserve(unittest.TestCase):
    def test_midpoint_without_analogs(self):
        reserve = estimate_reserve(_claim(), _coverage())
        self.assertEqual((reserve.low, reserve.high), (500.0, 1500.0))
        self.assertEqual(reserve.point, 1000.0)

    def test_analog_median_sets_point(self):
        reserve = estimate_reserve(
            _claim(), _coverage(),
            analog_amounts=[800.0, 900.0, 1000.0],
            analog_claim_ids=["A", "B", "C"],
        )
        self.assertEqual(reserve.point, 900.0)
        self.assertEqual(reserve.analog_claim_ids, ["A", "B", "C"])
        self.assertIn("analog median", reserve.basis)

    def test_analog_clamped_to_high(self):
        reserve = estimate_reserve(
            _claim(), _coverage(),
            analog_amounts=[1400.0, 1600.0, 2000.0],
        )
        self.assertEqual(reserve.point, 1500.0)

    def test_analog_clamped_to_low(self):
        reserve = estimate_reserve(
            _claim(), _coverage(),
            analog_amounts=[100.0, 200.0, 300.0],
        )
        self.assertEqual(reserve.point, 500.0)

    def test_too_few_analogs_ignored(self):
        reserve = estimate_reserve(
            _claim(), _coverage(), analog_amounts=[900.0, 950.0]
        )
        self.assertEqual(reserve.point, 1000.0)

    def test_property_severe_range(self):
        claim = _claim(line="property", damage_severity="severe",
                       claimed_amount=85000.0)
        reserve = estimate_reserve(claim, _coverage(limit_applied=250000.0))
        self.assertEqual((reserve.low, reserve.high), (25000.0, 100000.0))
        self.assertEqual(reserve.point, 62500.0)

    def test_range_not_capped_by_limit(self):
        # A reserve above the limit is real: the breach rule must see it.
        claim = _claim(line="property", damage_severity="total",
                       claimed_amount=200000.0)
        reserve = estimate_reserve(claim, _coverage(limit_applied=100000.0))
        self.assertEqual(reserve.high, 300000.0)
        self.assertEqual(reserve.point, 200000.0)

    def test_all_ranges_present(self):
        for line in ("auto", "property"):
            for severity in ("minor", "moderate", "severe", "total"):
                self.assertIn((line, severity), RANGES)


if __name__ == "__main__":
    unittest.main()
