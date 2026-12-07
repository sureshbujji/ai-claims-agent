"""Triage routing: fast_track / standard / investigation / siu_referral / denied.

Decided by coverage, fraud score, reserve size and completeness — in that
priority order. A denied claim routes to ``denied``; a claim whose coverage
could not be determined routes to investigation for manual review.
"""

from __future__ import annotations

from .models import CoverageDecision, FraudAssessment, ReserveEstimate, TriageDecision


def triage_claim(
    *,
    coverage: CoverageDecision,
    fraud: FraudAssessment,
    reserve: ReserveEstimate,
    completeness: float,
    fraud_high_threshold: float = 60.0,
    fraud_siu_threshold: float = 85.0,
    investigation_reserve: float = 50000.0,
    fast_track_reserve: float = 5000.0,
) -> TriageDecision:
    """Route one assessed claim."""
    if coverage.covered is False:
        return TriageDecision(
            route="denied",
            reasons=[f"coverage denied: {coverage.reason}"],
        )
    if coverage.insufficient_data:
        return TriageDecision(
            route="investigation",
            reasons=["coverage could not be determined — manual review required"],
        )
    if fraud.risk_score >= fraud_siu_threshold:
        return TriageDecision(
            route="siu_referral",
            reasons=[
                f"fraud risk score {fraud.risk_score} at or above SIU threshold "
                f"{fraud_siu_threshold:.0f}",
                *(f"signal: {s.code} — {s.detail}" for s in fraud.signals),
            ],
        )
    reasons: list[str] = []
    if fraud.risk_score >= fraud_high_threshold:
        reasons.append(
            f"fraud risk score {fraud.risk_score} at or above {fraud_high_threshold:.0f}"
        )
    if reserve.point > investigation_reserve:
        reasons.append(
            f"reserve point ${reserve.point:,.2f} above ${investigation_reserve:,.0f}"
        )
    if completeness < 0.5:
        reasons.append(f"completeness {completeness:.2f} below 0.50")
    if reasons:
        return TriageDecision(route="investigation", reasons=reasons)
    if (
        fraud.risk_score < 25
        and completeness >= 0.8
        and reserve.point <= fast_track_reserve
    ):
        return TriageDecision(
            route="fast_track",
            reasons=[
                f"low fraud score {fraud.risk_score}, completeness {completeness:.2f}, "
                f"reserve ${reserve.point:,.2f}"
            ],
        )
    return TriageDecision(
        route="standard",
        reasons=[
            f"fraud score {fraud.risk_score}, completeness {completeness:.2f}, "
            f"reserve ${reserve.point:,.2f}"
        ],
    )
