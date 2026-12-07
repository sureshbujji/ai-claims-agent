"""Coverage determination: policy lookup + rule-based covered/denied.

Rules decide. An LLM provider may *suggest* a reading (see providers.py),
but the decision here is pure policy arithmetic: is the policy known and
active, did the loss fall inside the policy period, and does a named
exclusion match the loss description or the claim documents?

When the policy or the facts are missing, the decision honestly abstains
(``insufficient_data``) instead of guessing.
"""

from __future__ import annotations

from .models import Claim, ClaimBook, CoverageDecision, Policy

# Exclusion code -> trigger phrases (matched case-insensitively against the
# claim description and document text).
EXCLUSION_KEYWORDS: dict[str, list[str]] = {
    "flood": ["flood", "rising water", "floodwater", "storm surge"],
    "earthquake": ["earthquake", "tremor", "seismic"],
    "wear_and_tear": [
        "wear and tear", "gradual deterioration", "rust", "corrosion",
        "normal wear", "age-related",
    ],
    "intentional_damage": ["intentional", "deliberate", "on purpose", "vandalism by owner"],
    "unlicensed_driver": ["unlicensed driver", "no license", "without a license", "suspended license"],
    "commercial_use": ["rideshare", "commercial use", "delivery for hire", "for hire"],
}


def _match_exclusion(policy: Policy, haystack: str) -> str | None:
    lowered = haystack.lower()
    for code in policy.exclusions:
        for phrase in EXCLUSION_KEYWORDS.get(code, []):
            if phrase in lowered:
                return code
    return None


def determine_coverage(
    claim: Claim, book: ClaimBook, *, provider_note: str = ""
) -> CoverageDecision:
    """Decide coverage for one claim against the book of policies."""
    policy = book.policy_by_id(claim.policy_id)
    if policy is None:
        return CoverageDecision(
            covered=None,
            insufficient_data=True,
            reason=f"policy {claim.policy_id!r} not found in the book",
        )
    if policy.status != "active":
        return CoverageDecision(
            covered=False,
            reason=f"policy {policy.policy_id} is {policy.status}, not active",
        )
    if not policy.covers_date(claim.loss_date.date()):
        return CoverageDecision(
            covered=False,
            reason=(
                f"loss date {claim.loss_date.date().isoformat()} is outside the "
                f"policy period {policy.effective_from.isoformat()} to "
                f"{policy.effective_to.isoformat()}"
            ),
        )
    haystack = claim.description + "\n" + "\n".join(
        doc.raw_text for doc in claim.documents
    )
    exclusion = _match_exclusion(policy, haystack)
    if exclusion is not None:
        return CoverageDecision(
            covered=False,
            exclusion_cited=exclusion,
            reason=f"loss matches policy exclusion {exclusion!r}",
        )
    covered_amount = min(claim.claimed_amount, policy.coverage_limit)
    return CoverageDecision(
        covered=True,
        covered_amount=round(covered_amount, 2),
        deductible_applied=policy.deductible,
        limit_applied=policy.coverage_limit,
        reason=(
            f"covered: claimed ${claim.claimed_amount:,.2f}, limit "
            f"${policy.coverage_limit:,.2f}, deductible "
            f"${policy.deductible:,.2f}"
            + (f" (provider note: {provider_note})" if provider_note else "")
        ),
    )
