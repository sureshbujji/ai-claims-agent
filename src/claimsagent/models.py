"""Core data models. Every model is JSON-serializable via to_dict()/from_dict().

All demo data is fictional (Harborline Mutual). Nothing here is real
insurance advice.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

LINES = ("auto", "property")
SEVERITIES = ("minor", "moderate", "severe", "total")
ROUTES = ("fast_track", "standard", "investigation", "siu_referral", "denied")
DOC_KINDS = (
    "repair_estimate",
    "police_report",
    "medical_bill",
    "photos_report",
    "invoice",
    "unknown",
)


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True)
class Policy:
    policy_id: str
    policyholder: str
    line: str  # "auto" | "property"
    coverage_limit: float
    deductible: float
    effective_from: date
    effective_to: date
    exclusions: list[str] = field(default_factory=list)
    status: str = "active"  # active | lapsed | cancelled

    def covers_date(self, when: date) -> bool:
        return self.effective_from <= when <= self.effective_to

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["effective_from"] = self.effective_from.isoformat()
        d["effective_to"] = self.effective_to.isoformat()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Policy":
        d = dict(data)
        d["effective_from"] = _parse_date(d["effective_from"])
        d["effective_to"] = _parse_date(d["effective_to"])
        return cls(**d)


@dataclass
class ClaimDocument:
    doc_id: str
    claim_id: str
    kind: str = "unknown"  # one of DOC_KINDS
    raw_text: str = ""
    extracted: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ClaimDocument":
        return cls(**data)


@dataclass
class Claim:
    claim_id: str
    policy_id: str
    claimant: str
    line: str  # "auto" | "property"
    loss_date: datetime
    reported_date: datetime
    description: str
    claimed_amount: float
    damage_severity: str  # one of SEVERITIES
    location: str = ""
    contact_phone: str = ""
    police_report_no: str | None = None
    documents: list[ClaimDocument] = field(default_factory=list)
    status: str = "intake"  # intake | triaged | investigating | settled | denied | referred_siu

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["loss_date"] = self.loss_date.isoformat()
        d["reported_date"] = self.reported_date.isoformat()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Claim":
        d = dict(data)
        d["loss_date"] = _parse_dt(d["loss_date"])
        d["reported_date"] = _parse_dt(d["reported_date"])
        d["documents"] = [
            ClaimDocument.from_dict(doc) for doc in d.get("documents", [])
        ]
        return cls(**d)


@dataclass
class ClaimBook:
    """A book of business: policies plus the claims filed against them."""

    policies: list[Policy] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    book_id: str = "default"

    def policy_by_id(self, policy_id: str) -> Policy | None:
        for policy in self.policies:
            if policy.policy_id == policy_id:
                return policy
        return None

    def claim_by_id(self, claim_id: str) -> Claim | None:
        for claim in self.claims:
            if claim.claim_id == claim_id:
                return claim
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "book_id": self.book_id,
            "policies": [p.to_dict() for p in self.policies],
            "claims": [c.to_dict() for c in self.claims],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ClaimBook":
        return cls(
            book_id=data.get("book_id", "default"),
            policies=[Policy.from_dict(p) for p in data.get("policies", [])],
            claims=[Claim.from_dict(c) for c in data.get("claims", [])],
        )


@dataclass
class CoverageDecision:
    covered: bool | None  # None = abstained (insufficient data)
    covered_amount: float = 0.0
    deductible_applied: float = 0.0
    limit_applied: float = 0.0
    exclusion_cited: str | None = None
    insufficient_data: bool = False
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CoverageDecision":
        return cls(**data)


@dataclass
class FraudSignal:
    code: str
    detail: str
    points: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FraudSignal":
        return cls(**data)


@dataclass
class FraudAssessment:
    risk_score: int  # 0-100
    signals: list[FraudSignal] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_score": self.risk_score,
            "signals": [s.to_dict() for s in self.signals],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FraudAssessment":
        return cls(
            risk_score=data["risk_score"],
            signals=[FraudSignal.from_dict(s) for s in data.get("signals", [])],
        )


@dataclass
class ReserveEstimate:
    low: float
    high: float
    point: float
    basis: str = ""
    analog_claim_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReserveEstimate":
        return cls(**data)


@dataclass
class TriageDecision:
    route: str  # one of ROUTES
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TriageDecision":
        return cls(**data)


@dataclass
class Settlement:
    settlement_id: str
    claim_id: str
    covered_amount: float
    deductible: float
    depreciation: float
    amount: float
    status: str = "staged"  # staged | approved | paid | rejected
    approved_by: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settlement":
        return cls(**data)


@dataclass
class Alert:
    alert_id: str
    rule: str
    severity: str  # low | medium | high
    message: str
    claim_id: str | None = None
    fired_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Alert":
        return cls(**data)


@dataclass
class ClaimAssessment:
    """Per-claim pipeline output, persisted alongside the claim."""

    claim_id: str
    completeness: float = 0.0
    coverage: CoverageDecision | None = None
    fraud: FraudAssessment | None = None
    reserve: ReserveEstimate | None = None
    triage: TriageDecision | None = None
    settlement_id: str | None = None
    duplicate_of: str | None = None
    possible_duplicate_of: str | None = None
    provider_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "completeness": self.completeness,
            "coverage": self.coverage.to_dict() if self.coverage else None,
            "fraud": self.fraud.to_dict() if self.fraud else None,
            "reserve": self.reserve.to_dict() if self.reserve else None,
            "triage": self.triage.to_dict() if self.triage else None,
            "settlement_id": self.settlement_id,
            "duplicate_of": self.duplicate_of,
            "possible_duplicate_of": self.possible_duplicate_of,
            "provider_note": self.provider_note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ClaimAssessment":
        return cls(
            claim_id=data["claim_id"],
            completeness=data.get("completeness", 0.0),
            coverage=CoverageDecision.from_dict(data["coverage"])
            if data.get("coverage")
            else None,
            fraud=FraudAssessment.from_dict(data["fraud"])
            if data.get("fraud")
            else None,
            reserve=ReserveEstimate.from_dict(data["reserve"])
            if data.get("reserve")
            else None,
            triage=TriageDecision.from_dict(data["triage"])
            if data.get("triage")
            else None,
            settlement_id=data.get("settlement_id"),
            duplicate_of=data.get("duplicate_of"),
            possible_duplicate_of=data.get("possible_duplicate_of"),
            provider_note=data.get("provider_note", ""),
        )
