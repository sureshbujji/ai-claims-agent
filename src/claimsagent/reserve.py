"""Reserve estimation: severity-based ranges + historical-analog comparison.

The point estimate starts at the severity range midpoint and moves to the
median of peer claims' covered amounts when enough analogs exist (clamped
inside the range). Ranges are deliberately not capped by the policy limit:
a reserve above the limit is what the reserve-breach alert rule catches.
"""

from __future__ import annotations

from statistics import median

from .models import Claim, CoverageDecision, ReserveEstimate

# (line, severity) -> (low, high) reserve range in dollars.
RANGES: dict[tuple[str, str], tuple[float, float]] = {
    ("auto", "minor"): (500.0, 1500.0),
    ("auto", "moderate"): (1500.0, 6000.0),
    ("auto", "severe"): (6000.0, 25000.0),
    ("auto", "total"): (25000.0, 60000.0),
    ("property", "minor"): (1000.0, 5000.0),
    ("property", "moderate"): (5000.0, 25000.0),
    ("property", "severe"): (25000.0, 100000.0),
    ("property", "total"): (100000.0, 300000.0),
}


def estimate_reserve(
    claim: Claim,
    coverage: CoverageDecision,
    *,
    analog_amounts: list[float] | None = None,
    analog_claim_ids: list[str] | None = None,
    min_analogs: int = 3,
) -> ReserveEstimate:
    """Estimate a reserve range for one claim."""
    low, high = RANGES.get(
        (claim.line, claim.damage_severity), (1000.0, 10000.0)
    )
    # Deliberately NOT capped by the policy limit: a reserve above the
    # limit is exactly what the reserve-breach alert rule must catch.
    point = (low + high) / 2.0
    basis = (
        f"severity range ${low:,.0f}-${high:,.0f} for "
        f"{claim.line}/{claim.damage_severity}"
    )
    analogs = analog_amounts or []
    analog_ids = analog_claim_ids or []
    if len(analogs) >= min_analogs:
        analog_median = median(analogs)
        point = min(max(analog_median, low), high)
        basis += f"; analog median ${analog_median:,.2f} from {len(analogs)} peers"
    return ReserveEstimate(
        low=round(low, 2),
        high=round(high, 2),
        point=round(point, 2),
        basis=basis,
        analog_claim_ids=analog_ids,
    )
