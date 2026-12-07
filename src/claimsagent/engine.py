"""Engine: orchestrates intake -> documents -> coverage -> fraud -> reserve
-> triage -> settlement staging -> alerts, and persists state + audit trail.

Pipeline order matters: coverage is computed for the whole book first
(reserves need peer covered amounts as analogs; fraud needs the whole book
for duplicate billing, velocity and shop concentration).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .alerts import AlertEngine, AlertRule, default_rules
from .config import Config
from .coverage import determine_coverage
from .documents import process_document
from .fraud import score_claim
from .intake import completeness_score, find_duplicates, load_json, load_jsonl
from .models import (
    Claim,
    ClaimAssessment,
    ClaimBook,
    Policy,
    Settlement,
)
from .providers import get_provider
from .reserve import estimate_reserve
from .settlement import calculate_settlement
from .store import AuditLog, JsonStore
from .triage import triage_claim

# Routes for which a settlement is staged. Investigation / SIU / denied
# claims get no settlement until a human clears them.
SETTLEMENT_ROUTES = ("fast_track", "standard")


def _state_paths(data_dir: str | Path) -> dict[str, Path]:
    base = Path(data_dir)
    return {
        "book": base / "book.json",
        "state": base / "state.json",
        "audit": base / "audit.jsonl",
    }


class Engine:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.paths = _state_paths(config.data_dir)
        self.state_store = JsonStore(self.paths["state"])
        self.audit = AuditLog(self.paths["audit"])

    # -- ingestion ---------------------------------------------------------
    def ingest_file(self, path: str | Path) -> ClaimBook:
        """Ingest an FNOL file (JSONL of claims, or a JSON book/policies)."""
        path = Path(path)
        book = self.load_book()
        if path.suffix.lower() == ".jsonl":
            claims = load_jsonl(path)
            book.claims.extend(claims)
            self.audit.append(
                {"action": "ingest", "source": str(path), "claims": len(claims)}
            )
        else:
            import json

            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "policies" in data:
                policies = [Policy.from_dict(p) for p in data["policies"]]
                book.policies.extend(policies)
                claims = [Claim.from_dict(c) for c in data.get("claims", [])]
                book.claims.extend(claims)
                self.audit.append(
                    {
                        "action": "ingest",
                        "source": str(path),
                        "policies": len(policies),
                        "claims": len(claims),
                    }
                )
            else:
                claims = load_json(path)
                book.claims.extend(claims)
                self.audit.append(
                    {"action": "ingest", "source": str(path), "claims": len(claims)}
                )
        JsonStore(self.paths["book"]).save(book.to_dict())
        return book

    def load_book(self) -> ClaimBook:
        data = JsonStore(self.paths["book"]).load()
        if data is None:
            return ClaimBook()
        return ClaimBook.from_dict(data)

    def save_book(self, book: ClaimBook) -> None:
        JsonStore(self.paths["book"]).save(book.to_dict())

    # -- pipeline ----------------------------------------------------------
    def run_pipeline(self, book: ClaimBook | None = None) -> dict:
        book = book or self.load_book()
        if not book.claims:
            raise ValueError(
                f"No claims found in {self.config.data_dir}; run 'intake' first."
            )
        state = self.state_store.load(default={}) or {}
        stored_settlements: dict[str, dict] = {
            s["claim_id"]: s for s in state.get("settlements", [])
        }
        stored_assessments = state.get("assessments", {})

        provider = get_provider(
            self.config.llm_provider,
            base_url=self.config.llm_base_url,
            api_key=self.config.llm_api_key,
            model=self.config.llm_model,
        )

        # Pass 1: documents, completeness, duplicates, coverage.
        assessments: dict[str, ClaimAssessment] = {}
        duplicates = {
            d["claim_id"]: d for d in find_duplicates(book.claims)
        }
        for claim in book.claims:
            for doc in claim.documents:
                process_document(doc)
            assessment = ClaimAssessment(claim_id=claim.claim_id)
            assessment.completeness = completeness_score(claim)
            dup = duplicates.get(claim.claim_id)
            if dup:
                if dup["kind"] == "exact":
                    assessment.duplicate_of = dup["duplicate_of"]
                else:
                    assessment.possible_duplicate_of = dup["duplicate_of"]
            policy = book.policy_by_id(claim.policy_id)
            assessment.provider_note = provider.suggest_coverage(
                claim.to_dict(), policy.to_dict() if policy else None
            )
            assessment.coverage = determine_coverage(
                claim, book, provider_note=assessment.provider_note
            )
            assessments[claim.claim_id] = assessment

        # Pass 2: fraud, reserve (peer analogs), triage, settlement staging.
        for claim in book.claims:
            assessment = assessments[claim.claim_id]
            assessment.fraud = score_claim(
                claim,
                claims=book.claims,
                completeness=assessment.completeness,
            )
            peers = [
                other
                for other in book.claims
                if other.claim_id != claim.claim_id
                and other.line == claim.line
                and other.damage_severity == claim.damage_severity
            ]
            peer_amounts = [
                assessments[o.claim_id].coverage.covered_amount
                for o in peers
                if assessments[o.claim_id].coverage
                and assessments[o.claim_id].coverage.covered is True
            ]
            peer_ids = [
                o.claim_id
                for o in peers
                if assessments[o.claim_id].coverage
                and assessments[o.claim_id].coverage.covered is True
            ]
            assessment.reserve = estimate_reserve(
                claim,
                assessment.coverage,
                analog_amounts=peer_amounts,
                analog_claim_ids=peer_ids,
                min_analogs=self.config.min_peers_for_analogs,
            )
            assessment.triage = triage_claim(
                coverage=assessment.coverage,
                fraud=assessment.fraud,
                reserve=assessment.reserve,
                completeness=assessment.completeness,
                fraud_high_threshold=self.config.fraud_high_threshold,
                fraud_siu_threshold=self.config.fraud_siu_threshold,
            )
            claim.status = {
                "fast_track": "triaged",
                "standard": "triaged",
                "investigation": "investigating",
                "siu_referral": "referred_siu",
                "denied": "denied",
            }[assessment.triage.route]
            if (
                assessment.coverage.covered is True
                and assessment.triage.route in SETTLEMENT_ROUTES
                and claim.claim_id not in stored_settlements
            ):
                settlement = calculate_settlement(
                    claim,
                    assessment.coverage,
                    settlement_id=f"STL-{claim.claim_id}",
                )
                stored_settlements[claim.claim_id] = settlement.to_dict()
                assessment.settlement_id = settlement.settlement_id
            elif claim.claim_id in stored_settlements:
                assessment.settlement_id = stored_settlements[
                    claim.claim_id
                ]["settlement_id"]

        # Alerts with persisted cooldowns.
        alert_engine = AlertEngine(
            cooldown_minutes=self.config.alert_cooldown_minutes,
            cooldowns=AlertEngine.cooldowns_from_dict(
                state.get("alert_cooldowns", {})
            ),
        )
        rules = [AlertRule.from_dict(r) for r in state.get("alert_rules", [])] or default_rules(
            fraud_high_threshold=self.config.fraud_high_threshold,
            reserve_breach_ratio=self.config.reserve_breach_ratio,
            sla_days=self.config.sla_days,
        )
        alerts = alert_engine.evaluate(
            rules, claims=book.claims, assessments=assessments
        )

        routes = Counter(
            a.triage.route for a in assessments.values() if a.triage
        )
        staged = [
            s for s in stored_settlements.values() if s["status"] == "staged"
        ]
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "book_id": book.book_id,
            "stats": {
                "claims": len(book.claims),
                "policies": len(book.policies),
                "routes": dict(routes),
                "denied": sum(
                    1
                    for a in assessments.values()
                    if a.coverage and a.coverage.covered is False
                ),
                "abstained": sum(
                    1
                    for a in assessments.values()
                    if a.coverage and a.coverage.insufficient_data
                ),
                "fraud_high": sum(
                    1
                    for a in assessments.values()
                    if a.fraud
                    and a.fraud.risk_score >= self.config.fraud_high_threshold
                ),
                "settlements_staged": len(staged),
                "staged_settlement_total": round(
                    sum(s["amount"] for s in staged), 2
                ),
                "alerts_fired": len(alerts),
            },
            "assessments": [a.to_dict() for a in assessments.values()],
            "settlements": list(stored_settlements.values()),
            "alerts": [a.to_dict() for a in alerts],
        }
        report["summary"] = provider.summarize(report)

        state["assessments"] = {
            a.claim_id: a.to_dict() for a in assessments.values()
        }
        state["settlements"] = list(stored_settlements.values())
        state["alert_rules"] = [r.to_dict() for r in rules]
        state["alert_cooldowns"] = alert_engine.cooldowns_to_dict()
        state["last_report"] = report
        self.state_store.save(state)
        self.save_book(book)
        self.audit.append(
            {
                "action": "pipeline",
                "claims": len(book.claims),
                "settlements_staged": len(staged),
                "alerts_fired": len(alerts),
            }
        )
        return report

    # -- lookups -----------------------------------------------------------
    def get_assessment(self, claim_id: str) -> ClaimAssessment:
        state = self.state_store.load(default={}) or {}
        raw = (state.get("assessments") or {}).get(claim_id)
        if raw is None:
            raise KeyError(f"No assessment for claim {claim_id!r}; run triage first")
        return ClaimAssessment.from_dict(raw)

    def list_settlements(self) -> list[Settlement]:
        state = self.state_store.load(default={}) or {}
        return [Settlement.from_dict(s) for s in state.get("settlements", [])]

    def get_settlement(self, settlement_id: str) -> Settlement:
        for settlement in self.list_settlements():
            if settlement.settlement_id == settlement_id:
                return settlement
        raise KeyError(f"No settlement with id {settlement_id!r}")

    # -- settlement workflow ----------------------------------------------
    def approve_settlement(self, settlement_id: str, approver: str) -> Settlement:
        from .settlement import approve

        state = self.state_store.load(default={}) or {}
        settlements = state.get("settlements", [])
        for raw in settlements:
            if raw["settlement_id"] == settlement_id:
                settlement = Settlement.from_dict(raw)
                approve(settlement, approver)
                raw.update(settlement.to_dict())
                self.state_store.save(state)
                self.audit.append(
                    {
                        "action": "approve",
                        "settlement_id": settlement_id,
                        "approver": approver,
                    }
                )
                return settlement
        raise KeyError(f"No settlement with id {settlement_id!r}")

    def pay_settlement(self, settlement_id: str, actor: str) -> Settlement:
        from .settlement import pay

        state = self.state_store.load(default={}) or {}
        settlements = state.get("settlements", [])
        for raw in settlements:
            if raw["settlement_id"] == settlement_id:
                settlement = Settlement.from_dict(raw)
                entry = pay(settlement, actor)
                raw.update(settlement.to_dict())
                self.state_store.save(state)
                self.audit.append(entry)
                book = self.load_book()
                claim = book.claim_by_id(settlement.claim_id)
                if claim is not None:
                    claim.status = "settled"
                    self.save_book(book)
                return settlement
        raise KeyError(f"No settlement with id {settlement_id!r}")

    def final_report(self, claim_id: str) -> dict:
        from .settlement import final_settlement_report

        book = self.load_book()
        claim = book.claim_by_id(claim_id)
        if claim is None:
            raise KeyError(f"No claim with id {claim_id!r}")
        assessment = self.get_assessment(claim_id)
        if not assessment.settlement_id:
            raise ValueError(
                f"claim {claim_id} has no staged settlement "
                "(denied, investigating or SIU-referred claims settle nothing)"
            )
        settlement = self.get_settlement(assessment.settlement_id)
        return final_settlement_report(claim, settlement)

    def list_alerts(self) -> list[dict]:
        state = self.state_store.load(default={}) or {}
        report = state.get("last_report") or {}
        return report.get("alerts", [])
