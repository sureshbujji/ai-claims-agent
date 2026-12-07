"""Demo: a fictional Harborline Mutual book of 40 claims.

All people, policies and amounts are invented. The generator is seeded, so
the same demo output repeats every run. Twelve hand-built claims exercise
the interesting paths (clean fast-track, duplicate billing, flood
exclusion, missing policy, velocity, late reporting, high reserve,
just-under-threshold); the remaining 28 are seeded random filler.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from .config import Config
from .engine import Engine
from .models import Claim, ClaimBook, ClaimDocument, Policy

SEED = 20261127
BASE_DATE = date(2026, 11, 1)

NAMES = [
    "Maya Chen", "Jordan Ellis", "Priya Nair", "Sam Ortiz", "Dana Whitfield",
    "Alex Romero", "Ravi Patel", "Nina Kowalski", "Tom Becker", "Grace Liu",
    "Omar Haddad", "Lena Fischer", "Chris Dalton", "Aisha Bello",
    "Marco Rossi", "Elena Petrova", "David Kim", "Sara Ahmed",
    "Ben Walsh", "Tara Singh", "Leo Martin", "Ivy Zhang",
    "Carlos Mendez", "Hannah Brooks", "Yuki Tanaka", "Owen Clarke",
    "Fatima Noor", "Jack Turner", "Mia Gallagher", "Noah Reed",
]

AUTO_VENDORS = [
    "Bayview Collision Center", "Harbor Auto Body", "Golden State Auto Repair",
    "Precision Auto Works",
]
PROPERTY_VENDORS = [
    "Summit Roofing Co", "Clearwater Plumbing", "Allied Restoration",
    "HomeFix Contractors",
]

# Filler pools exclude the special-claims people and vendors, so the
# hand-built claims keep exactly the fraud profile they were designed for
# (e.g. CLM-0001 stays a clean fast-track: no velocity, no shop signal).
RANDOM_NAMES = NAMES[10:]
RANDOM_AUTO_VENDORS = ["Golden State Auto Repair", "Precision Auto Works"]
RANDOM_PROPERTY_VENDORS = ["Summit Roofing Co", "HomeFix Contractors"]

AUTO_DESCRIPTIONS = [
    "Rear-end collision at a stoplight; rear bumper and tail light damaged.",
    "Side impact at an intersection; front door and fender dented.",
    "Windshield cracked by road debris on the highway.",
    "Parked car struck in a parking lot; side mirror and quarter panel damaged.",
    "Low-speed collision in a driveway; front bumper scratched and cracked.",
]
PROPERTY_DESCRIPTIONS = [
    "Kitchen pipe burst overnight; flooring and cabinets water-damaged.",
    "Roof shingles damaged in a windstorm; leak above the master bedroom.",
    "Water heater leaked in the garage; drywall and stored items damaged.",
    "Garage door buckled after a fallen tree branch struck it.",
    "Hail damaged the roof and gutters during an overnight storm.",
]

LOCATIONS = [
    "Fremont, CA", "San Jose, CA", "Oakland, CA", "Hayward, CA",
    "Newark, CA", "Pleasanton, CA", "Milpitas, CA", "Union City, CA",
]

AMOUNT_RANGES = {
    ("auto", "minor"): (400.0, 1600.0),
    ("auto", "moderate"): (1500.0, 6000.0),
    ("auto", "severe"): (6000.0, 25000.0),
    ("auto", "total"): (25000.0, 60000.0),
    ("property", "minor"): (1000.0, 5000.0),
    ("property", "moderate"): (5000.0, 25000.0),
    ("property", "severe"): (25000.0, 100000.0),
    ("property", "total"): (100000.0, 250000.0),
}


def _dt(day: int, hour: int = 10, minute: int = 30) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=timezone.utc)


def _doc(doc_id: str, claim_id: str, kind: str, text: str) -> ClaimDocument:
    return ClaimDocument(doc_id=doc_id, claim_id=claim_id, kind=kind, raw_text=text)


def build_policies() -> list[Policy]:
    policies = [
        Policy("POL-AUTO-001", "Maya Chen", "auto", 25000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-002", "Jordan Ellis", "auto", 50000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["unlicensed_driver"]),
        Policy("POL-AUTO-003", "Sam Ortiz", "auto", 25000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["commercial_use"]),
        Policy("POL-AUTO-004", "Priya Nair", "auto", 50000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-005", "Ravi Patel", "auto", 25000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), ["wear_and_tear"]),
        Policy("POL-AUTO-006", "Ravi Patel", "auto", 25000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-007", "Ravi Patel", "auto", 50000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-008", "Grace Liu", "auto", 50000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-009", "Omar Haddad", "auto", 25000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-010", "Lena Fischer", "auto", 25000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-011", "Chris Dalton", "auto", 50000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-AUTO-012", "Aisha Bello", "auto", 25000.0, 500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-PROP-001", "Dana Whitfield", "property", 250000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["flood"]),
        Policy("POL-PROP-002", "Nina Kowalski", "property", 100000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["earthquake"]),
        Policy("POL-PROP-003", "Tom Becker", "property", 250000.0, 2500.0,
               date(2026, 1, 1), date(2026, 12, 31), ["wear_and_tear"]),
        Policy("POL-PROP-004", "Tom Becker", "property", 250000.0, 2500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-PROP-005", "Marco Rossi", "property", 100000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["flood"]),
        Policy("POL-PROP-006", "Elena Petrova", "property", 100000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-PROP-007", "David Kim", "property", 250000.0, 2500.0,
               date(2026, 1, 1), date(2026, 12, 31), []),
        Policy("POL-PROP-008", "Sara Ahmed", "property", 100000.0, 1000.0,
               date(2026, 1, 1), date(2026, 12, 31), ["earthquake"]),
    ]
    return policies


def _special_claims() -> list[Claim]:
    claims = [
        # 1. Clean low-value auto claim: fast-track, settlement $1,210.00.
        Claim(
            claim_id="CLM-0001", policy_id="POL-AUTO-001", claimant="Maya Chen",
            line="auto", loss_date=_dt(3), reported_date=_dt(4, 9),
            description=AUTO_DESCRIPTIONS[0], claimed_amount=1800.0,
            damage_severity="minor", location="Fremont, CA",
            contact_phone="510-555-0142", police_report_no="FR-2026-1187",
            documents=[
                _doc("DOC-0001-1", "CLM-0001", "repair_estimate",
                     "Repair estimate\nVendor: Bayview Collision Center\n"
                     "Labor $1,200.00\nParts $600.00\nTotal $1,800.00"),
            ],
        ),
        # 2-4. Duplicate billing: Harbor Auto Body billed $2,450.00 twice;
        #     the shop appears on three claims. CLM-0002 also sits just
        #     under the $5,000 threshold, so it scores 70 -> investigation.
        Claim(
            claim_id="CLM-0002", policy_id="POL-AUTO-002", claimant="Jordan Ellis",
            line="auto", loss_date=_dt(5), reported_date=_dt(6, 9),
            description=AUTO_DESCRIPTIONS[1], claimed_amount=4950.0,
            damage_severity="moderate", location="San Jose, CA",
            contact_phone="408-555-0119", police_report_no="SJ-2026-0442",
            documents=[
                _doc("DOC-0002-1", "CLM-0002", "invoice",
                     "Invoice\nVendor: Harbor Auto Body\nInvoice No.: INV-8841\n"
                     "Repairs $2,450.00\nAmount due $2,450.00"),
            ],
        ),
        Claim(
            claim_id="CLM-0003", policy_id="POL-AUTO-004", claimant="Priya Nair",
            line="auto", loss_date=_dt(7), reported_date=_dt(8, 9),
            description=AUTO_DESCRIPTIONS[4], claimed_amount=2450.0,
            damage_severity="moderate", location="Oakland, CA",
            contact_phone="510-555-0177",
            documents=[
                _doc("DOC-0003-1", "CLM-0003", "invoice",
                     "Invoice\nVendor: Harbor Auto Body\nInvoice No.: INV-8841\n"
                     "Repairs $2,450.00\nAmount due $2,450.00"),
            ],
        ),
        Claim(
            claim_id="CLM-0004", policy_id="POL-AUTO-003", claimant="Sam Ortiz",
            line="auto", loss_date=_dt(9), reported_date=_dt(10, 9),
            description=AUTO_DESCRIPTIONS[3], claimed_amount=3100.0,
            damage_severity="moderate", location="Hayward, CA",
            contact_phone="510-555-0123", police_report_no="HW-2026-0091",
            documents=[
                _doc("DOC-0004-1", "CLM-0004", "repair_estimate",
                     "Repair estimate\nVendor: Harbor Auto Body\n"
                     "Labor $1,900.00\nParts $1,200.00\nTotal $3,100.00"),
            ],
        ),
        # 5. Named exclusion: flood damage on a flood-excluded policy.
        Claim(
            claim_id="CLM-0005", policy_id="POL-PROP-001", claimant="Dana Whitfield",
            line="property", loss_date=_dt(6), reported_date=_dt(7, 9),
            description="Flood water from the storm entered the ground floor "
            "and damaged flooring and drywall.",
            claimed_amount=12000.0, damage_severity="moderate",
            location="Newark, CA", contact_phone="510-555-0165",
            documents=[
                _doc("DOC-0005-1", "CLM-0005", "photos_report",
                     "Photo report: 12 inspection photos of flood damage to "
                     "ground floor flooring and drywall."),
            ],
        ),
        # 6. Missing policy: coverage abstains.
        Claim(
            claim_id="CLM-0006", policy_id="POL-UNKNOWN-999", claimant="Alex Romero",
            line="auto", loss_date=_dt(8), reported_date=_dt(9, 9),
            description=AUTO_DESCRIPTIONS[2], claimed_amount=900.0,
            damage_severity="minor", location="Fremont, CA",
            contact_phone="510-555-0188",
            documents=[
                _doc("DOC-0006-1", "CLM-0006", "repair_estimate",
                     "Repair estimate\nVendor: Precision Auto Works\n"
                     "Labor $500.00\nParts $400.00\nTotal $900.00"),
            ],
        ),
        # 7-9. Velocity: three claims by Ravi Patel inside 90 days.
        Claim(
            claim_id="CLM-0007", policy_id="POL-AUTO-005", claimant="Ravi Patel",
            line="auto", loss_date=_dt(2), reported_date=_dt(3, 9),
            description=AUTO_DESCRIPTIONS[0], claimed_amount=700.0,
            damage_severity="minor", location="Fremont, CA",
            contact_phone="510-555-0131",
            documents=[
                _doc("DOC-0007-1", "CLM-0007", "repair_estimate",
                     "Repair estimate\nVendor: Golden State Auto Repair\n"
                     "Labor $400.00\nParts $300.00\nTotal $700.00"),
            ],
        ),
        Claim(
            claim_id="CLM-0008", policy_id="POL-AUTO-006", claimant="Ravi Patel",
            line="auto", loss_date=_dt(10), reported_date=_dt(11, 9),
            description=AUTO_DESCRIPTIONS[3], claimed_amount=850.0,
            damage_severity="minor", location="Milpitas, CA",
            contact_phone="510-555-0131", police_report_no="ML-2026-0210",
            documents=[
                _doc("DOC-0008-1", "CLM-0008", "repair_estimate",
                     "Repair estimate\nVendor: Precision Auto Works\n"
                     "Labor $500.00\nParts $350.00\nTotal $850.00"),
            ],
        ),
        Claim(
            claim_id="CLM-0009", policy_id="POL-AUTO-007", claimant="Ravi Patel",
            line="auto", loss_date=_dt(18), reported_date=_dt(19, 9),
            description=AUTO_DESCRIPTIONS[1], claimed_amount=1100.0,
            damage_severity="minor", location="Fremont, CA",
            contact_phone="510-555-0131",
            documents=[
                _doc("DOC-0009-1", "CLM-0009", "repair_estimate",
                     "Repair estimate\nVendor: Bayview Collision Center\n"
                     "Labor $650.00\nParts $450.00\nTotal $1,100.00"),
            ],
        ),
        # 10. Late reporting: 45 days after the loss.
        Claim(
            claim_id="CLM-0010", policy_id="POL-PROP-002", claimant="Nina Kowalski",
            line="property",
            loss_date=datetime(2026, 9, 20, 10, 30, tzinfo=timezone.utc),
            reported_date=_dt(4, 9),
            description=PROPERTY_DESCRIPTIONS[0], claimed_amount=2200.0,
            damage_severity="minor", location="Pleasanton, CA",
            contact_phone="925-555-0144",
            documents=[
                _doc("DOC-0010-1", "CLM-0010", "invoice",
                     "Invoice\nVendor: Clearwater Plumbing\nInvoice No.: INV-2210\n"
                     "Repairs $2,200.00\nAmount due $2,200.00"),
            ],
        ),
        # 11. Total property loss: reserve point above $50,000.
        Claim(
            claim_id="CLM-0011", policy_id="POL-PROP-004", claimant="Tom Becker",
            line="property", loss_date=_dt(12), reported_date=_dt(13, 9),
            description="House fire destroyed the roof and upper floor; "
            "the structure is a total loss.",
            claimed_amount=185000.0,
            damage_severity="total", location="Fremont, CA",
            contact_phone="510-555-0199", police_report_no="FR-2026-1203",
            documents=[
                _doc("DOC-0011-1", "CLM-0011", "repair_estimate",
                     "Repair estimate\nVendor: Allied Restoration\n"
                     "Labor $105,000.00\nParts $80,000.00\nTotal $185,000.00"),
            ],
        ),
        # 12. Just under the $10,000 threshold.
        Claim(
            claim_id="CLM-0012", policy_id="POL-AUTO-008", claimant="Grace Liu",
            line="auto", loss_date=_dt(14), reported_date=_dt(15, 9),
            description=AUTO_DESCRIPTIONS[1], claimed_amount=9950.0,
            damage_severity="moderate", location="San Jose, CA",
            contact_phone="408-555-0156", police_report_no="SJ-2026-0517",
            documents=[
                _doc("DOC-0012-1", "CLM-0012", "repair_estimate",
                     "Repair estimate\nVendor: Golden State Auto Repair\n"
                     "Labor $6,000.00\nParts $3,950.00\nTotal $9,950.00"),
            ],
        ),
    ]
    return claims


def _random_claims(rng: random.Random, start: int, count: int) -> list[Claim]:
    claims: list[Claim] = []
    auto_policies = [f"POL-AUTO-{i:03d}" for i in range(1, 13)]
    prop_policies = [f"POL-PROP-{i:03d}" for i in range(1, 9)]
    severities = ["minor", "minor", "minor", "moderate", "moderate",
                  "moderate", "severe", "severe", "total"]
    for n in range(start, start + count):
        line = rng.choice(["auto", "auto", "property"])
        severity = rng.choice(severities)
        low, high = AMOUNT_RANGES[(line, severity)]
        amount = round(rng.uniform(low, high), 2)
        policy_id = rng.choice(auto_policies if line == "auto" else prop_policies)
        claimant = rng.choice(RANDOM_NAMES)
        loss_day = rng.randint(1, 26)
        loss = _dt(loss_day)
        reported = loss + timedelta(days=rng.randint(0, 2))
        description = rng.choice(
            AUTO_DESCRIPTIONS if line == "auto" else PROPERTY_DESCRIPTIONS
        )
        vendor = rng.choice(
            RANDOM_AUTO_VENDORS if line == "auto" else RANDOM_PROPERTY_VENDORS
        )
        labor = round(amount * 0.6, 2)
        parts = round(amount - labor, 2)
        doc_kind = rng.choice(["repair_estimate", "invoice", "photos_report"])
        if doc_kind == "photos_report":
            text = (
                f"Photo report: {rng.randint(4, 18)} inspection photos of the "
                f"damage described in claim CLM-{n:04d}."
            )
        elif doc_kind == "invoice":
            text = (
                f"Invoice\nVendor: {vendor}\nInvoice No.: INV-{rng.randint(1000, 9999)}\n"
                f"Repairs ${amount:,.2f}\nAmount due ${amount:,.2f}"
            )
        else:
            text = (
                f"Repair estimate\nVendor: {vendor}\n"
                f"Labor ${labor:,.2f}\nParts ${parts:,.2f}\nTotal ${amount:,.2f}"
            )
        claims.append(
            Claim(
                claim_id=f"CLM-{n:04d}",
                policy_id=policy_id,
                claimant=claimant,
                line=line,
                loss_date=loss,
                reported_date=reported,
                description=description,
                claimed_amount=amount,
                damage_severity=severity,
                location=rng.choice(LOCATIONS),
                contact_phone=f"510-555-{rng.randint(1000, 9999):04d}",
                police_report_no=(
                    f"FR-2026-{rng.randint(1000, 9999)}"
                    if rng.random() < 0.5
                    else None
                ),
                documents=[
                    _doc(f"DOC-{n:04d}-1", f"CLM-{n:04d}", doc_kind, text)
                ],
            )
        )
    return claims


def build_demo_book() -> ClaimBook:
    """Build the deterministic 40-claim demo book."""
    rng = random.Random(SEED)
    claims = _special_claims() + _random_claims(rng, 13, 28)
    return ClaimBook(policies=build_policies(), claims=claims, book_id="harborline-demo")


def run_demo(data_dir: str) -> dict:
    """Build the demo book, save it, and run the full pipeline."""
    config = Config.from_env(data_dir=data_dir)
    engine = Engine(config)
    book = build_demo_book()
    engine.save_book(book)
    engine.audit.append(
        {"action": "demo", "book": book.book_id, "claims": len(book.claims)}
    )
    return engine.run_pipeline(book)


def print_report(report: dict) -> None:
    stats = report["stats"]
    print("ai-claims-agent demo — Harborline Mutual (fictional data)")
    print(f"Claims: {stats['claims']}  Policies: {stats['policies']}")
    print("Triage routes:")
    for route, count in sorted(stats["routes"].items()):
        print(f"  {route}: {count}")
    print(f"Coverage denied: {stats['denied']}  Coverage abstained: {stats['abstained']}")
    print(f"High fraud score (>=60): {stats['fraud_high']}")
    print(
        f"Settlements staged: {stats['settlements_staged']}  "
        f"Total staged value: ${stats['staged_settlement_total']:,.2f}"
    )
    print(f"Alerts fired: {stats['alerts_fired']}")
    top_fraud = sorted(
        (
            a
            for a in report["assessments"]
            if a["fraud"] and a["fraud"]["risk_score"] >= 60
        ),
        key=lambda a: -a["fraud"]["risk_score"],
    )[:5]
    if top_fraud:
        print("Top fraud scores:")
        for a in top_fraud:
            codes = ", ".join(s["code"] for s in a["fraud"]["signals"])
            print(f"  {a['claim_id']}: {a['fraud']['risk_score']} ({codes})")
    print(f"Summary: {report.get('summary', '')}")
