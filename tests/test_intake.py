"""Tests for intake: strict validation, duplicates, completeness."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from claimsagent.intake import (
    IngestionError,
    completeness_score,
    find_duplicates,
    load_json,
    load_jsonl,
    parse_record,
)
from claimsagent.models import Claim


def _record(**overrides):
    base = {
        "claim_id": "CLM-1",
        "policy_id": "POL-AUTO-001",
        "claimant": "Maya Chen",
        "line": "auto",
        "loss_date": "2026-11-03T10:30:00+00:00",
        "reported_date": "2026-11-04T09:00:00+00:00",
        "description": "Rear-end collision.",
        "claimed_amount": 1800.0,
        "damage_severity": "minor",
        "location": "Fremont, CA",
        "contact_phone": "510-555-0142",
        "police_report_no": "FR-2026-1187",
        "documents": [{"doc_id": "D1", "kind": "invoice", "raw_text": "Invoice $1,800.00"}],
    }
    base.update(overrides)
    return base


def _claim(**overrides) -> Claim:
    return parse_record(_record(**overrides))


class TestParseRecord(unittest.TestCase):
    def test_valid_record(self):
        claim = _claim()
        self.assertEqual(claim.claim_id, "CLM-1")
        self.assertEqual(claim.claimed_amount, 1800.0)
        self.assertEqual(len(claim.documents), 1)
        self.assertEqual(claim.documents[0].claim_id, "CLM-1")

    def test_missing_field_names_it(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(claimant=None)
        self.assertIn("claimant", str(ctx.exception))

    def test_bad_line(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(line="health")
        self.assertIn("line", str(ctx.exception))

    def test_bad_severity(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(damage_severity="catastrophic")
        self.assertIn("damage_severity", str(ctx.exception))

    def test_negative_amount(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(claimed_amount=-5.0)
        self.assertIn("claimed_amount", str(ctx.exception))

    def test_zero_amount(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(claimed_amount=0)
        self.assertIn("claimed_amount", str(ctx.exception))

    def test_non_numeric_amount(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(claimed_amount="1800")
        self.assertIn("claimed_amount", str(ctx.exception))

    def test_loss_after_report(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(loss_date="2026-11-05T10:30:00+00:00")
        self.assertIn("loss_date", str(ctx.exception))

    def test_bad_date_format(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(loss_date="Nov 3 2026")
        self.assertIn("loss_date", str(ctx.exception))

    def test_empty_claimant(self):
        with self.assertRaises(IngestionError) as ctx:
            _claim(claimant="   ")
        self.assertIn("claimant", str(ctx.exception))

    def test_non_object_record(self):
        with self.assertRaises(IngestionError):
            parse_record(["not", "a", "dict"], 1)


class TestLoadFiles(unittest.TestCase):
    def test_load_jsonl_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.jsonl"
            path.write_text(
                json.dumps(_record()) + "\n" + json.dumps(_record(claim_id="CLM-2")) + "\n",
                encoding="utf-8",
            )
            claims = load_jsonl(path)
            self.assertEqual(len(claims), 2)
            self.assertEqual(claims[1].claim_id, "CLM-2")

    def test_load_jsonl_rejects_bad_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.jsonl"
            path.write_text(
                json.dumps(_record()) + "\n" + json.dumps(_record(claimed_amount=-1)) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(IngestionError) as ctx:
                load_jsonl(path)
            self.assertIn("claimed_amount", str(ctx.exception))

    def test_load_jsonl_rejects_duplicate_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.jsonl"
            path.write_text(
                json.dumps(_record()) + "\n" + json.dumps(_record()) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(IngestionError) as ctx:
                load_jsonl(path)
            self.assertIn("CLM-1", str(ctx.exception))

    def test_load_jsonl_rejects_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.jsonl"
            path.write_text("{broken json\n", encoding="utf-8")
            with self.assertRaises(IngestionError):
                load_jsonl(path)

    def test_load_json_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.json"
            path.write_text(json.dumps([_record(), _record(claim_id="CLM-2")]), encoding="utf-8")
            self.assertEqual(len(load_json(path)), 2)


class TestDuplicates(unittest.TestCase):
    def test_exact_duplicate(self):
        c1 = _claim(claim_id="CLM-1")
        c2 = _claim(claim_id="CLM-2")
        dups = find_duplicates([c1, c2])
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["kind"], "exact")
        self.assertEqual(dups[0]["duplicate_of"], "CLM-1")

    def test_possible_duplicate(self):
        c1 = _claim(claim_id="CLM-1")
        c2 = _claim(claim_id="CLM-2", claimed_amount=1900.0)
        dups = find_duplicates([c1, c2])
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["kind"], "possible")

    def test_no_duplicates(self):
        c1 = _claim(claim_id="CLM-1")
        c2 = _claim(claim_id="CLM-2", claimant="Someone Else")
        self.assertEqual(find_duplicates([c1, c2]), [])

    def test_claimant_case_insensitive(self):
        c1 = _claim(claim_id="CLM-1")
        c2 = _claim(claim_id="CLM-2", claimant="maya chen")
        self.assertEqual(len(find_duplicates([c1, c2])), 1)


class TestCompleteness(unittest.TestCase):
    def test_full_completeness(self):
        self.assertEqual(completeness_score(_claim()), 1.0)

    def test_partial_completeness(self):
        claim = _claim(location="", contact_phone="", police_report_no=None)
        # description + severity + documents present = 3/6
        self.assertEqual(completeness_score(claim), 0.5)

    def test_minimal_completeness(self):
        claim = _claim(
            location="", contact_phone="", police_report_no=None, documents=[]
        )
        self.assertEqual(completeness_score(claim), 0.33)


if __name__ == "__main__":
    unittest.main()
