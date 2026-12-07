"""FNOL intake: strict validation, duplicate detection, completeness scoring.

A file is wholesale-rejected on any invalid record, and the error names the
bad line and field. Duplicate claim ids inside one file are rejected.
Business duplicates (same policy + claimant + loss date + amount) are
flagged, not rejected — the pipeline decides what to do with them.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import LINES, SEVERITIES, Claim, ClaimDocument

REQUIRED_FIELDS = (
    "claim_id",
    "policy_id",
    "claimant",
    "line",
    "loss_date",
    "reported_date",
    "description",
    "claimed_amount",
    "damage_severity",
)

# Optional fields counted by completeness scoring (6 slots).
COMPLETENESS_FIELDS = (
    "description",
    "location",
    "contact_phone",
    "police_report_no",
    "damage_severity",
    "documents",
)


class IngestionError(ValueError):
    """Raised when a record fails strict validation; names the bad field."""


def _parse_datetime(value: Any, field_name: str, line_no: int) -> datetime:
    if not isinstance(value, str):
        raise IngestionError(
            f"line {line_no}: field 'loss_date' must be an ISO date string"
            if field_name == "loss_date"
            else f"line {line_no}: field {field_name!r} must be an ISO date string"
        )
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise IngestionError(
            f"line {line_no}: field {field_name!r} is not a valid ISO date: {value!r}"
        ) from exc


def parse_record(record: dict[str, Any], line_no: int = 0) -> Claim:
    """Validate one FNOL record strictly and return a Claim.

    Raises IngestionError naming the bad field on any problem.
    """
    if not isinstance(record, dict):
        raise IngestionError(f"line {line_no}: record must be a JSON object")
    for field_name in REQUIRED_FIELDS:
        if field_name not in record or record[field_name] in (None, ""):
            raise IngestionError(
                f"line {line_no}: missing required field {field_name!r}"
            )
    line = record["line"]
    if line not in LINES:
        raise IngestionError(
            f"line {line_no}: field 'line' must be one of {sorted(LINES)}, got {line!r}"
        )
    severity = record["damage_severity"]
    if severity not in SEVERITIES:
        raise IngestionError(
            f"line {line_no}: field 'damage_severity' must be one of "
            f"{sorted(SEVERITIES)}, got {severity!r}"
        )
    amount = record["claimed_amount"]
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise IngestionError(
            f"line {line_no}: field 'claimed_amount' must be a number, got {amount!r}"
        )
    if amount <= 0:
        raise IngestionError(
            f"line {line_no}: field 'claimed_amount' must be > 0, got {amount!r}"
        )
    loss_date = _parse_datetime(record["loss_date"], "loss_date", line_no)
    reported_date = _parse_datetime(
        record["reported_date"], "reported_date", line_no
    )
    if loss_date > reported_date:
        raise IngestionError(
            f"line {line_no}: field 'loss_date' ({record['loss_date']}) is after "
            f"'reported_date' ({record['reported_date']})"
        )
    claimant = record["claimant"]
    if not isinstance(claimant, str) or not claimant.strip():
        raise IngestionError(
            f"line {line_no}: field 'claimant' must be a non-empty string"
        )
    documents: list[ClaimDocument] = []
    for idx, raw_doc in enumerate(record.get("documents", []) or []):
        if not isinstance(raw_doc, dict):
            raise IngestionError(
                f"line {line_no}: documents[{idx}] must be an object"
            )
        doc_id = raw_doc.get("doc_id") or f"{record['claim_id']}-doc-{idx + 1}"
        documents.append(
            ClaimDocument(
                doc_id=str(doc_id),
                claim_id=str(record["claim_id"]),
                kind=str(raw_doc.get("kind", "unknown")),
                raw_text=str(raw_doc.get("raw_text", "")),
                extracted=dict(raw_doc.get("extracted", {}) or {}),
            )
        )
    return Claim(
        claim_id=str(record["claim_id"]),
        policy_id=str(record["policy_id"]),
        claimant=claimant.strip(),
        line=line,
        loss_date=loss_date,
        reported_date=reported_date,
        description=str(record["description"]),
        claimed_amount=float(amount),
        damage_severity=severity,
        location=str(record.get("location", "") or ""),
        contact_phone=str(record.get("contact_phone", "") or ""),
        police_report_no=record.get("police_report_no"),
        documents=documents,
    )


def load_jsonl(path: str | Path) -> list[Claim]:
    """Load and strictly validate a JSONL FNOL file.

    The whole file is rejected on the first invalid record.
    """
    path = Path(path)
    claims: list[Claim] = []
    seen_ids: set[str] = set()
    for line_no, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise IngestionError(f"line {line_no}: invalid JSON: {exc}") from exc
        claim = parse_record(record, line_no)
        if claim.claim_id in seen_ids:
            raise IngestionError(
                f"line {line_no}: duplicate claim_id {claim.claim_id!r} in file"
            )
        seen_ids.add(claim.claim_id)
        claims.append(claim)
    return claims


def load_json(path: str | Path) -> list[Claim]:
    """Load a JSON file holding either a list of records or a claim book."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    records = data.get("claims", data) if isinstance(data, dict) else data
    if not isinstance(records, list):
        raise IngestionError("JSON file must hold a list of claim records")
    claims: list[Claim] = []
    seen_ids: set[str] = set()
    for idx, record in enumerate(records, start=1):
        claim = parse_record(record, idx)
        if claim.claim_id in seen_ids:
            raise IngestionError(
                f"record {idx}: duplicate claim_id {claim.claim_id!r} in file"
            )
        seen_ids.add(claim.claim_id)
        claims.append(claim)
    return claims


def completeness_score(claim: Claim) -> float:
    """Fraction of the six completeness fields present, 0.0-1.0.

    description / damage_severity are required at intake so they always
    count; location, contact_phone and police_report_no count when
    non-empty; documents counts when at least one document is attached.
    """
    present = 0
    if claim.description.strip():
        present += 1
    if claim.location.strip():
        present += 1
    if claim.contact_phone.strip():
        present += 1
    if claim.police_report_no:
        present += 1
    if claim.damage_severity in SEVERITIES:
        present += 1
    if claim.documents:
        present += 1
    return round(present / len(COMPLETENESS_FIELDS), 2)


def find_duplicates(claims: list[Claim]) -> list[dict[str, Any]]:
    """Detect business duplicates across a claim list.

    Exact duplicate: same policy, claimant (case-insensitive), loss date
    (calendar day) and claimed amount. Possible duplicate: same policy,
    claimant and loss date but a different amount.
    """
    results: list[dict[str, Any]] = []
    seen: dict[tuple, Claim] = {}
    for claim in claims:
        key = (
            claim.policy_id,
            claim.claimant.strip().lower(),
            claim.loss_date.date(),
            round(claim.claimed_amount, 2),
        )
        near_key = (
            claim.policy_id,
            claim.claimant.strip().lower(),
            claim.loss_date.date(),
        )
        if key in seen:
            results.append(
                {
                    "claim_id": claim.claim_id,
                    "duplicate_of": seen[key].claim_id,
                    "kind": "exact",
                }
            )
        elif near_key in seen:
            results.append(
                {
                    "claim_id": claim.claim_id,
                    "duplicate_of": seen[near_key].claim_id,
                    "kind": "possible",
                }
            )
        else:
            seen[key] = claim
            seen[near_key] = claim
    return results
