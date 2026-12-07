"""Golden eval: deterministic checks with hand-computed expectations.

Run:  PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-eval eval
   or PYTHONPATH=src python3 eval/golden_eval.py
Exit code 0 only when every check passes.
"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from claimsagent.alerts import AlertEngine, AlertRule, default_rules  # noqa: E402
from claimsagent.config import Config  # noqa: E402
from claimsagent.coverage import determine_coverage  # noqa: E402
from claimsagent.demo import build_demo_book  # noqa: E402
from claimsagent.documents import classify, extract_fields  # noqa: E402
from claimsagent.engine import Engine  # noqa: E402
from claimsagent.fraud import score_claim  # noqa: E402
from claimsagent.intake import (  # noqa: E402
    IngestionError,
    find_duplicates,
    parse_record,
)
from claimsagent.models import (  # noqa: E402
    Claim,
    ClaimAssessment,
    ClaimBook,
    ClaimDocument,
    CoverageDecision,
    FraudAssessment,
    Policy,
    ReserveEstimate,
)
from claimsagent.reserve import estimate_reserve  # noqa: E402
from claimsagent.settlement import (  # noqa: E402
    approve,
    calculate_settlement,
    final_settlement_report,
    pay,
)
from claimsagent.store import AuditLog  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(condition), detail))
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))


def _claim(**overrides) -> Claim:
    base = dict(
        claim_id="CLM-T1",
        policy_id="POL-AUTO-001",
        claimant="Test Person",
        line="auto",
        loss_date=datetime(2026, 11, 3, 10, 30, tzinfo=timezone.utc),
        reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
        description="Rear-end collision at a stoplight.",
        claimed_amount=1800.0,
        damage_severity="minor",
        location="Fremont, CA",
        contact_phone="510-555-0000",
        police_report_no="FR-2026-0001",
    )
    base.update(overrides)
    return Claim(**base)


def _policy(**overrides) -> Policy:
    from datetime import date

    base = dict(
        policy_id="POL-AUTO-001",
        policyholder="Test Person",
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


def main() -> int:
    # 1. Clean low-value auto claim fast-tracks with a computed settlement.
    #    covered 1800 - deductible 500 - depreciation 5% (90) = $1,210.00.
    with tempfile.TemporaryDirectory() as tmp:
        engine = Engine(Config.from_env(data_dir=tmp))
        book = build_demo_book()
        engine.save_book(book)
        report = engine.run_pipeline(book)
        by_id = {a["claim_id"]: a for a in report["assessments"]}
        clean = by_id["CLM-0001"]
        settlement = next(
            s for s in report["settlements"] if s["claim_id"] == "CLM-0001"
        )
        check(
            "golden: clean claim fast-tracks with $1,210 settlement",
            clean["triage"]["route"] == "fast_track"
            and clean["fraud"]["risk_score"] == 0
            and settlement["amount"] == 1210.0
            and settlement["status"] == "staged",
            f"route={clean['triage']['route']} fraud={clean['fraud']['risk_score']} "
            f"amount={settlement['amount']}",
        )

        # 2. Duplicate billing scores high fraud and routes to investigation.
        #    35 (duplicate billing) + 20 (shop concentration) + 15 (just
        #    under the $5,000 threshold) = 70.
        dup = by_id["CLM-0002"]
        codes = {s["code"] for s in dup["fraud"]["signals"]}
        check(
            "golden: duplicate billing scores 70, routes to investigation",
            dup["fraud"]["risk_score"] == 70
            and dup["triage"]["route"] == "investigation"
            and codes == {"duplicate_billing", "shop_concentration", "just_under_threshold"},
            f"score={dup['fraud']['risk_score']} route={dup['triage']['route']} codes={codes}",
        )

        # 3. Named exclusion: flood damage on a flood-excluded policy.
        flood = by_id["CLM-0005"]
        check(
            "golden: flood exclusion denies with the exclusion cited",
            flood["coverage"]["covered"] is False
            and flood["coverage"]["exclusion_cited"] == "flood"
            and flood["triage"]["route"] == "denied"
            and flood["settlement_id"] is None,
            f"coverage={flood['coverage']}",
        )

        # 4. Missing policy: coverage abstains instead of guessing.
        missing = by_id["CLM-0006"]
        check(
            "golden: missing policy abstains (insufficient_data)",
            missing["coverage"]["covered"] is None
            and missing["coverage"]["insufficient_data"] is True
            and missing["triage"]["route"] == "investigation",
            f"coverage={missing['coverage']}",
        )

        # 5. Approval gate: pay before approve is blocked; approve then
        #    pay works and writes an audit entry.
        settlement_obj = engine.get_settlement("STL-CLM-0001")
        blocked = False
        try:
            pay(settlement_obj, "tester")
        except ValueError:
            blocked = True
        check("golden: pay before approve is blocked", blocked)
        approve(settlement_obj, "Maya Fernwood")
        approved_ok = (
            settlement_obj.status == "approved"
            and settlement_obj.approved_by == "Maya Fernwood"
        )
        check("golden: approve moves staged -> approved", approved_ok)
        audit = AuditLog(Path(tmp) / "audit.jsonl")
        entry = pay(settlement_obj, "Maya Fernwood")
        audit.append(entry)
        check(
            "golden: pay after approve writes audit entry",
            settlement_obj.status == "paid"
            and audit.read_all()[-1]["action"] == "paid (simulated)",
            f"status={settlement_obj.status}",
        )

        # 6. Final settlement report refused while the settlement is staged.
        staged = calculate_settlement(
            _claim(claim_id="CLM-T2"),
            CoverageDecision(
                covered=True, covered_amount=1800.0,
                deductible_applied=500.0, limit_applied=25000.0,
            ),
            settlement_id="STL-CLM-T2",
        )
        refused = False
        try:
            final_settlement_report(_claim(claim_id="CLM-T2"), staged)
        except ValueError:
            refused = True
        check("golden: final report refused while staged", refused)

    # 7. Cooldown suppresses a re-fire: second identical run fires 0.
    now = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    rules = default_rules()
    alert_engine = AlertEngine(cooldown_minutes=60, now=now)
    claim = _claim()
    assessment = ClaimAssessment(claim_id="CLM-T1")
    assessment.fraud = FraudAssessment(risk_score=70, signals=[])
    assessment.coverage = CoverageDecision(
        covered=True, covered_amount=1800.0,
        deductible_applied=500.0, limit_applied=25000.0,
    )
    assessment.reserve = ReserveEstimate(
        low=500.0, high=1500.0, point=1000.0
    )
    first = alert_engine.evaluate(
        rules, claims=[claim], assessments={"CLM-T1": assessment}
    )
    second = alert_engine.evaluate(
        rules, claims=[claim], assessments={"CLM-T1": assessment}
    )
    check(
        "golden: cooldown suppresses identical re-fire",
        len(first) == 1 and len(second) == 0,
        f"first={len(first)} second={len(second)}",
    )

    # 8. Strict intake rejects a bad record, naming the bad field.
    bad_record = {
        "claim_id": "CLM-BAD", "policy_id": "POL-AUTO-001",
        "claimant": "Bad Actor", "line": "auto",
        "loss_date": "2026-11-03T10:30:00+00:00",
        "reported_date": "2026-11-04T09:00:00+00:00",
        "description": "Bad claim.", "claimed_amount": -5.0,
        "damage_severity": "minor",
    }
    try:
        parse_record(bad_record, 1)
        check("golden: bad claimed_amount rejected", False, "no error raised")
    except IngestionError as exc:
        check(
            "golden: bad claimed_amount rejected naming the field",
            "claimed_amount" in str(exc),
            str(exc),
        )
    late_record = dict(bad_record, claimed_amount=100.0,
                       loss_date="2026-11-05T10:30:00+00:00")
    try:
        parse_record(late_record, 2)
        check("golden: loss after report rejected", False, "no error raised")
    except IngestionError as exc:
        check(
            "golden: loss after report rejected naming the field",
            "loss_date" in str(exc),
            str(exc),
        )

    # 9. Duplicate-claim detection flags exact and possible duplicates.
    c1 = _claim(claim_id="CLM-D1")
    c2 = _claim(claim_id="CLM-D2")
    c3 = _claim(claim_id="CLM-D3", claimed_amount=1900.0)
    dups = find_duplicates([c1, c2, c3])
    check(
        "golden: duplicate detection flags exact + possible",
        len(dups) == 2
        and dups[0]["kind"] == "exact"
        and dups[0]["duplicate_of"] == "CLM-D1"
        and dups[1]["kind"] == "possible",
        f"got {dups}",
    )

    # 10. Document classification + extraction is deterministic.
    text = (
        "Repair estimate\nVendor: Bayview Collision Center\n"
        "Labor $1,200.00\nParts $600.00\nTotal $1,800.00"
    )
    fields = extract_fields(text)
    check(
        "golden: document classify + extract",
        classify(text) == "repair_estimate"
        and fields["amounts"] == [1200.0, 600.0, 1800.0]
        and fields["vendor"] == "Bayview Collision Center",
        f"kind={classify(text)} fields={fields}",
    )

    # 11. Reserve analog median: peers [8000, 9000, 10000] -> point 9000.
    prop_claim = _claim(
        claim_id="CLM-T3", line="property", damage_severity="moderate",
        claimed_amount=9500.0,
    )
    reserve = estimate_reserve(
        prop_claim,
        CoverageDecision(
            covered=True, covered_amount=9500.0,
            deductible_applied=1000.0, limit_applied=100000.0,
        ),
        analog_amounts=[8000.0, 9000.0, 10000.0],
        analog_claim_ids=["CLM-A", "CLM-B", "CLM-C"],
    )
    check(
        "golden: reserve analog median sets the point",
        reserve.point == 9000.0 and reserve.low == 5000.0 and reserve.high == 25000.0,
        f"got {reserve}",
    )

    # 12. Velocity: three claims by one claimant inside 90 days.
    trio = [
        _claim(claim_id=f"CLM-V{i}", claimant="Ravi Patel",
               loss_date=datetime(2026, 11, d, 10, 30, tzinfo=timezone.utc))
        for i, d in enumerate((2, 10, 18), start=1)
    ]
    scored = score_claim(trio[2], claims=trio, completeness=1.0)
    check(
        "golden: velocity signal fires for 3 claims in 90 days",
        any(s.code == "velocity" for s in scored.signals),
        f"signals={[s.code for s in scored.signals]}",
    )

    # 13. Late reporting: reported 45 days after the loss.
    late = _claim(
        claim_id="CLM-L1",
        loss_date=datetime(2026, 9, 20, 10, 30, tzinfo=timezone.utc),
        reported_date=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc),
    )
    scored_late = score_claim(late, claims=[late], completeness=1.0)
    check(
        "golden: late-reporting signal fires at 45 days",
        any(s.code == "late_reporting" for s in scored_late.signals),
        f"signals={[s.code for s in scored_late.signals]}",
    )

    # 14. Settlement math, property severe: 85000 - 2500 - 10% (8500) = 74000.
    sev_claim = _claim(
        claim_id="CLM-T4", line="property", damage_severity="severe",
        claimed_amount=85000.0,
    )
    sev_settlement = calculate_settlement(
        sev_claim,
        CoverageDecision(
            covered=True, covered_amount=85000.0,
            deductible_applied=2500.0, limit_applied=250000.0,
        ),
        settlement_id="STL-CLM-T4",
    )
    check(
        "golden: settlement math with depreciation",
        sev_settlement.amount == 74000.0 and sev_settlement.depreciation == 8500.0,
        f"amount={sev_settlement.amount} depreciation={sev_settlement.depreciation}",
    )

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"\nGolden eval: {passed}/{len(RESULTS)} passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
