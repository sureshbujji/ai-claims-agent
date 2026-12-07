"""Fraud signals: rule-based red-flag scoring, 0-100.

Rules decide; a provider may add suggestions but never changes the score.
A high score never auto-denies a claim — it routes the claim to
investigation or SIU referral for a human to decide.
"""

from __future__ import annotations

from datetime import datetime
from statistics import median

from .models import Claim, ClaimDocument, FraudAssessment, FraudSignal

POINTS = {
    "duplicate_billing": 35,
    "timeline_inconsistency": 25,
    "velocity": 25,
    "just_under_threshold": 15,
    "shop_concentration": 20,
    "amount_spike": 20,
    "late_reporting": 15,
    "low_completeness": 10,
}

THRESHOLDS = (1000.0, 5000.0, 10000.0, 25000.0, 50000.0, 100000.0)
VELOCITY_WINDOW_DAYS = 90
VELOCITY_MIN_CLAIMS = 3
LATE_REPORTING_DAYS = 30
SHOP_CONCENTRATION_MIN = 3


def _vendor_amount_index(
    claims: list[Claim],
) -> dict[tuple[str, float], set[str]]:
    """Map (vendor, amount) -> claim ids, from extracted document fields."""
    index: dict[tuple[str, float], set[str]] = {}
    for claim in claims:
        for doc in claim.documents:
            vendor = (doc.extracted or {}).get("vendor")
            for amount in (doc.extracted or {}).get("amounts", []):
                if vendor:
                    index.setdefault((vendor.strip().lower(), round(amount, 2)), set()).add(
                        claim.claim_id
                    )
    return index


def _vendor_claim_counts(claims: list[Claim]) -> dict[str, set[str]]:
    counts: dict[str, set[str]] = {}
    for claim in claims:
        vendors = {
            (doc.extracted or {}).get("vendor", "").strip().lower()
            for doc in claim.documents
            if (doc.extracted or {}).get("vendor")
        }
        for vendor in vendors:
            counts.setdefault(vendor, set()).add(claim.claim_id)
    return counts


def score_claim(
    claim: Claim,
    *,
    claims: list[Claim],
    completeness: float = 1.0,
) -> FraudAssessment:
    """Score one claim against the whole book. Deterministic."""
    signals: list[FraudSignal] = []

    # Duplicate billing: same vendor + same amount billed on another claim.
    index = _vendor_amount_index(claims)
    for doc in claim.documents:
        vendor = (doc.extracted or {}).get("vendor")
        for amount in (doc.extracted or {}).get("amounts", []):
            others = index.get((vendor.strip().lower(), round(amount, 2)), set()) - {
                claim.claim_id
            } if vendor else set()
            if others:
                signals.append(
                    FraudSignal(
                        code="duplicate_billing",
                        detail=(
                            f"vendor {vendor!r} billed ${amount:,.2f} on claim(s) "
                            f"{', '.join(sorted(others))} as well"
                        ),
                        points=POINTS["duplicate_billing"],
                    )
                )
                break
        if any(s.code == "duplicate_billing" for s in signals):
            break

    # Timeline inconsistency: a document dated before the loss.
    doc_dates = [
        d
        for doc in claim.documents
        for d in (doc.extracted or {}).get("dates", [])
    ]
    loss_iso = claim.loss_date.date().isoformat()
    if any(d < loss_iso for d in doc_dates):
        signals.append(
            FraudSignal(
                code="timeline_inconsistency",
                detail=f"a claim document is dated before the loss date {loss_iso}",
                points=POINTS["timeline_inconsistency"],
            )
        )

    # Velocity: 3+ claims by the same claimant inside 90 days.
    claimant_claims = [
        c
        for c in claims
        if c.claimant.strip().lower() == claim.claimant.strip().lower()
        and abs((c.loss_date.date() - claim.loss_date.date()).days)
        <= VELOCITY_WINDOW_DAYS
    ]
    if len(claimant_claims) >= VELOCITY_MIN_CLAIMS:
        signals.append(
            FraudSignal(
                code="velocity",
                detail=(
                    f"{len(claimant_claims)} claims by {claim.claimant!r} within "
                    f"{VELOCITY_WINDOW_DAYS} days"
                ),
                points=POINTS["velocity"],
            )
        )

    # Amount just under a round threshold (within 5% below it).
    for threshold in THRESHOLDS:
        if 0.95 * threshold <= claim.claimed_amount < threshold:
            signals.append(
                FraudSignal(
                    code="just_under_threshold",
                    detail=(
                        f"claimed ${claim.claimed_amount:,.2f} sits just under the "
                        f"${threshold:,.0f} threshold"
                    ),
                    points=POINTS["just_under_threshold"],
                )
            )
            break

    # Repair-shop concentration: same vendor on 3+ claims.
    for vendor, claim_ids in _vendor_claim_counts(claims).items():
        if len(claim_ids) >= SHOP_CONCENTRATION_MIN and claim.claim_id in claim_ids:
            signals.append(
                FraudSignal(
                    code="shop_concentration",
                    detail=(
                        f"vendor {vendor!r} appears on {len(claim_ids)} claims"
                    ),
                    points=POINTS["shop_concentration"],
                )
            )

    # Amount spike: claimed > 3x the peer median for line + severity.
    peers = [
        c.claimed_amount
        for c in claims
        if c.claim_id != claim.claim_id
        and c.line == claim.line
        and c.damage_severity == claim.damage_severity
    ]
    if len(peers) >= 3:
        peer_median = median(peers)
        if peer_median > 0 and claim.claimed_amount > 3 * peer_median:
            signals.append(
                FraudSignal(
                    code="amount_spike",
                    detail=(
                        f"claimed ${claim.claimed_amount:,.2f} is more than 3x the "
                        f"peer median ${peer_median:,.2f} for "
                        f"{claim.line}/{claim.damage_severity}"
                    ),
                    points=POINTS["amount_spike"],
                )
            )

    # Late reporting: reported more than 30 days after the loss.
    if (claim.reported_date.date() - claim.loss_date.date()).days > LATE_REPORTING_DAYS:
        signals.append(
            FraudSignal(
                code="late_reporting",
                detail=(
                    f"reported {(claim.reported_date.date() - claim.loss_date.date()).days} "
                    f"days after the loss"
                ),
                points=POINTS["late_reporting"],
            )
        )

    # Low completeness.
    if completeness < 0.5:
        signals.append(
            FraudSignal(
                code="low_completeness",
                detail=f"completeness {completeness:.2f} is below 0.50",
                points=POINTS["low_completeness"],
            )
        )

    total = min(100, sum(s.points for s in signals))
    return FraudAssessment(risk_score=total, signals=signals)
