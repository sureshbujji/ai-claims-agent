"""Tests for the demo: deterministic 40-claim Harborline Mutual book."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout

from claimsagent.demo import build_demo_book, print_report, run_demo


class TestDemo(unittest.TestCase):
    def test_book_shape(self):
        book = build_demo_book()
        self.assertEqual(len(book.claims), 40)
        self.assertEqual(len(book.policies), 20)
        self.assertEqual(book.book_id, "harborline-demo")
        auto = [p for p in book.policies if p.line == "auto"]
        prop = [p for p in book.policies if p.line == "property"]
        self.assertEqual(len(auto), 12)
        self.assertEqual(len(prop), 8)

    def test_deterministic(self):
        first = build_demo_book()
        second = build_demo_book()
        self.assertEqual(first.to_dict(), second.to_dict())

    def test_special_claims_present(self):
        book = build_demo_book()
        by_id = {c.claim_id: c for c in book.claims}
        self.assertEqual(by_id["CLM-0001"].claimed_amount, 1800.0)
        self.assertEqual(by_id["CLM-0002"].claimed_amount, 4950.0)
        self.assertEqual(by_id["CLM-0005"].policy_id, "POL-PROP-001")
        self.assertEqual(by_id["CLM-0006"].policy_id, "POL-UNKNOWN-999")
        self.assertEqual(by_id["CLM-0011"].claimed_amount, 185000.0)

    def test_run_demo_produces_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_demo(tmp)
            stats = report["stats"]
            self.assertEqual(stats["claims"], 40)
            self.assertEqual(stats["denied"], 1)
            self.assertEqual(stats["abstained"], 1)
            by_id = {a["claim_id"]: a for a in report["assessments"]}
            self.assertEqual(by_id["CLM-0001"]["triage"]["route"], "fast_track")
            self.assertEqual(by_id["CLM-0002"]["triage"]["route"], "investigation")
            self.assertEqual(by_id["CLM-0011"]["triage"]["route"], "investigation")

    def test_run_demo_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            first = run_demo(tmp1)
            second = run_demo(tmp2)
            self.assertEqual(first["stats"], second["stats"])
            self.assertEqual(
                [a["claim_id"] for a in first["assessments"]],
                [a["claim_id"] for a in second["assessments"]],
            )

    def test_print_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_demo(tmp)
            buf = io.StringIO()
            with redirect_stdout(buf):
                print_report(report)
            text = buf.getvalue()
            self.assertIn("Harborline Mutual", text)
            self.assertIn("Claims: 40", text)
            self.assertIn("Settlements staged:", text)

    def test_demo_persists_book(self):
        import json
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            run_demo(tmp)
            stored = json.loads((Path(tmp) / "book.json").read_text(encoding="utf-8"))
            self.assertEqual(len(stored["claims"]), 40)


if __name__ == "__main__":
    unittest.main()
