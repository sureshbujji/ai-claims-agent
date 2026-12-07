"""Settlement: calculation + the approval gate.

Settlement amount = covered amount − deductible − depreciation, capped at
the policy limit (the covered amount is already limit-capped).

Every settlement is created ``staged``. Only an explicit ``approve()`` with
a named approver moves it to ``approved``; ``pay()`` (simulated, audited)
moves it to ``paid``. Nothing is ever auto-executed or auto-paid. A final
settlement report is refused while the settlement is still staged.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .models import Claim, CoverageDecision, Settlement

# Depreciation rate by (line, severity), applied to the covered amount.
DEPRECIATION_RATES: dict[tuple[str, str], float] = {
    ("auto", "minor"): 0.05,
    ("auto", "moderate"): 0.10,
    ("auto", "severe"): 0.15,
    ("auto", "total"): 0.20,
    ("property", "minor"): 0.0,
    ("property", "moderate"): 0.05,
    ("property", "severe"): 0.10,
    ("property", "total"): 0.15,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def calculate_settlement(
    claim: Claim, coverage: CoverageDecision, *, settlement_id: str
) -> Settlement:
    """Stage a settlement for a covered claim."""
    if coverage.covered is not True:
        raise ValueError(
            "cannot stage a settlement for a claim that is not covered "
            f"(covered={coverage.covered})"
        )
    rate = DEPRECIATION_RATES.get((claim.line, claim.damage_severity), 0.0)
    depreciation = round(coverage.covered_amount * rate, 2)
    amount = round(
        max(0.0, coverage.covered_amount - coverage.deductible_applied - depreciation),
        2,
    )
    settlement = Settlement(
        settlement_id=settlement_id,
        claim_id=claim.claim_id,
        covered_amount=coverage.covered_amount,
        deductible=coverage.deductible_applied,
        depreciation=depreciation,
        amount=amount,
    )
    settlement.history.append(
        {
            "at": _now(),
            "action": "staged",
            "amount": amount,
            "detail": (
                f"covered ${coverage.covered_amount:,.2f} - deductible "
                f"${coverage.deductible_applied:,.2f} - depreciation "
                f"${depreciation:,.2f} ({rate:.0%})"
            ),
        }
    )
    return settlement


def approve(settlement: Settlement, approver: str) -> Settlement:
    """Move a staged settlement to approved. Requires a named approver."""
    if not approver or not approver.strip():
        raise ValueError("approve() requires a named approver")
    if settlement.status != "staged":
        raise ValueError(
            f"cannot approve settlement {settlement.settlement_id} in status "
            f"{settlement.status!r} (must be 'staged')"
        )
    settlement.status = "approved"
    settlement.approved_by = approver.strip()
    settlement.history.append(
        {"at": _now(), "action": "approved", "approver": approver.strip()}
    )
    return settlement


def pay(settlement: Settlement, actor: str) -> dict:
    """Simulate paying an approved settlement. Appends an audit entry."""
    if settlement.status != "approved":
        raise ValueError(
            f"cannot pay settlement {settlement.settlement_id} in status "
            f"{settlement.status!r} (must be 'approved')"
        )
    settlement.status = "paid"
    settlement.history.append(
        {"at": _now(), "action": "paid (simulated)", "actor": actor}
    )
    return {
        "action": "paid (simulated)",
        "settlement_id": settlement.settlement_id,
        "claim_id": settlement.claim_id,
        "amount": settlement.amount,
        "actor": actor,
    }


def reject(settlement: Settlement, actor: str, reason: str = "") -> Settlement:
    """Reject a staged settlement."""
    if settlement.status != "staged":
        raise ValueError(
            f"cannot reject settlement {settlement.settlement_id} in status "
            f"{settlement.status!r} (must be 'staged')"
        )
    settlement.status = "rejected"
    settlement.history.append(
        {"at": _now(), "action": "rejected", "actor": actor, "reason": reason}
    )
    return settlement


def final_settlement_report(claim: Claim, settlement: Settlement) -> dict:
    """The final settlement report — refused while the settlement is staged."""
    if settlement.status == "staged":
        raise ValueError(
            f"final settlement report for claim {claim.claim_id} is refused: "
            f"settlement {settlement.settlement_id} is still staged "
            "(approve it first)"
        )
    return {
        "claim_id": claim.claim_id,
        "claimant": claim.claimant,
        "settlement_id": settlement.settlement_id,
        "status": settlement.status,
        "covered_amount": settlement.covered_amount,
        "deductible": settlement.deductible,
        "depreciation": settlement.depreciation,
        "amount": settlement.amount,
        "approved_by": settlement.approved_by,
        "generated_at": _now(),
        "disclaimer": (
            "Demo output with synthetic data. Not real insurance advice."
        ),
    }
