"""Tests for the CLI: intake / triage / coverage / approve / settle /
report / serve / demo / eval."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from claimsagent.cli import main


class TestCli(unittest.TestCase):
    def _run(self, tmp, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--data-dir", tmp, *args])
        return code, buf.getvalue()

    def test_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._run(tmp, "demo")
            self.assertEqual(code, 0)
            self.assertIn("Claims: 40", out)
            self.assertIn("Harborline Mutual", out)

    def test_intake_then_triage(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(__file__).resolve().parents[1] / "examples" / "harborline_sample.jsonl"
            code, out = self._run(tmp, "intake", str(src))
            self.assertEqual(code, 0)
            self.assertIn("3 claims", out)
            code, out = self._run(tmp, "triage")
            self.assertEqual(code, 0)
            stats = json.loads(out)
            self.assertEqual(stats["claims"], 3)

    def test_intake_bad_file_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.jsonl"
            bad.write_text('{"claim_id": "X", "claimed_amount": -1}\n', encoding="utf-8")
            code, _ = self._run(tmp, "intake", str(bad))
            self.assertEqual(code, 1)

    def test_triage_one_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, out = self._run(tmp, "triage", "--claim-id", "CLM-0001")
            self.assertEqual(code, 0)
            assessment = json.loads(out)
            self.assertEqual(assessment["triage"]["route"], "fast_track")

    def test_triage_unknown_claim_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, _ = self._run(tmp, "triage", "--claim-id", "CLM-NOPE")
            self.assertEqual(code, 1)

    def test_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, out = self._run(tmp, "coverage", "CLM-0005")
            self.assertEqual(code, 0)
            decision = json.loads(out)
            self.assertFalse(decision["covered"])
            self.assertEqual(decision["exclusion_cited"], "flood")

    def test_coverage_unknown_claim_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, _ = self._run(tmp, "coverage", "CLM-NOPE")
            self.assertEqual(code, 1)

    def test_approve_settle_report_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, out = self._run(tmp, "report", "--claim-id", "CLM-0001")
            self.assertEqual(code, 1)  # refused while staged
            code, out = self._run(
                tmp, "approve", "STL-CLM-0001", "--approver", "Maya Fernwood"
            )
            self.assertEqual(code, 0)
            self.assertIn("Approved STL-CLM-0001", out)
            code, out = self._run(
                tmp, "settle", "STL-CLM-0001", "--actor", "Maya Fernwood"
            )
            self.assertEqual(code, 0)
            self.assertIn("$1,210.00", out)
            code, out = self._run(tmp, "report", "--claim-id", "CLM-0001")
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertEqual(report["status"], "paid")
            self.assertEqual(report["amount"], 1210.0)

    def test_approve_unknown_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, _ = self._run(tmp, "approve", "STL-NOPE", "--approver", "Tester")
            self.assertEqual(code, 1)

    def test_settle_before_approve_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, _ = self._run(tmp, "settle", "STL-CLM-0001")
            self.assertEqual(code, 1)

    def test_report_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._run(tmp, "demo")
            code, out = self._run(tmp, "report")
            self.assertEqual(code, 0)
            stats = json.loads(out)
            self.assertEqual(stats["claims"], 40)

    def test_eval(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self._run(tmp, "eval")
            self.assertEqual(code, 0)
            self.assertIn("Golden eval:", out)


if __name__ == "__main__":
    unittest.main()
