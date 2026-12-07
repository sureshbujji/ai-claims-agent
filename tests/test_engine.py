"""Tests for the engine: ingestion, pipeline, settlement workflow."""

import json
import tempfile
import unittest
from pathlib import Path

from claimsagent.config import Config
from claimsagent.demo import build_demo_book
from claimsagent.engine import Engine


class TestEngine(unittest.TestCase):
    def _engine(self, tmp):
        return Engine(Config.from_env(data_dir=tmp))

    def test_ingest_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            src = Path(__file__).resolve().parents[1] / "examples" / "harborline_sample.jsonl"
            book = engine.ingest_file(src)
            self.assertEqual(len(book.claims), 3)
            self.assertEqual(book.claims[0].claim_id, "CLM-S1")

    def test_ingest_rejects_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            bad = Path(tmp) / "bad.jsonl"
            bad.write_text('{"claim_id": "X", "claimed_amount": -1}\n', encoding="utf-8")
            with self.assertRaises(Exception):
                engine.ingest_file(bad)

    def test_ingest_book_json_with_policies(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book_path = Path(tmp) / "source-book.json"
            demo = build_demo_book()
            book_path.write_text(json.dumps(demo.to_dict()), encoding="utf-8")
            book = engine.ingest_file(book_path)
            self.assertEqual(len(book.policies), 20)
            self.assertEqual(len(book.claims), 40)

    def test_load_book_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = engine.load_book()
            self.assertEqual(book.claims, [])
            self.assertEqual(book.policies, [])

    def test_pipeline_on_demo_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            report = engine.run_pipeline(book)
            stats = report["stats"]
            self.assertEqual(stats["claims"], 40)
            self.assertEqual(stats["policies"], 20)
            self.assertGreater(stats["settlements_staged"], 0)
            self.assertIn("summary", report)
            self.assertTrue(report["summary"])

    def test_pipeline_assessments_cover_all_claims(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            report = engine.run_pipeline(book)
            self.assertEqual(len(report["assessments"]), 40)
            by_id = {a["claim_id"]: a for a in report["assessments"]}
            self.assertEqual(by_id["CLM-0001"]["triage"]["route"], "fast_track")
            self.assertEqual(by_id["CLM-0002"]["fraud"]["risk_score"], 70)
            self.assertEqual(by_id["CLM-0005"]["coverage"]["exclusion_cited"], "flood")
            self.assertTrue(by_id["CLM-0006"]["coverage"]["insufficient_data"])

    def test_pipeline_twice_no_duplicate_settlements(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            first = engine.run_pipeline(book)
            second = engine.run_pipeline(book)
            self.assertEqual(
                len(first["settlements"]), len(second["settlements"])
            )
            ids = [s["settlement_id"] for s in second["settlements"]]
            self.assertEqual(len(ids), len(set(ids)))

    def test_second_pipeline_run_fires_zero_new_alerts(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            first = engine.run_pipeline(book)
            second = engine.run_pipeline(book)
            self.assertGreater(len(first["alerts"]), 0)
            self.assertEqual(len(second["alerts"]), 0)

    def test_approve_pay_flow_through_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            engine.run_pipeline(book)
            settlement = engine.approve_settlement("STL-CLM-0001", "Maya Fernwood")
            self.assertEqual(settlement.status, "approved")
            paid = engine.pay_settlement("STL-CLM-0001", "Maya Fernwood")
            self.assertEqual(paid.status, "paid")
            self.assertEqual(paid.amount, 1210.0)
            audit = engine.audit.read_all()
            self.assertEqual(audit[-1]["action"], "paid (simulated)")

    def test_pay_before_approve_blocked_in_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            engine.run_pipeline(book)
            with self.assertRaises(ValueError):
                engine.pay_settlement("STL-CLM-0001", "tester")

    def test_approve_unknown_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            with self.assertRaises(KeyError):
                engine.approve_settlement("STL-NOPE", "tester")

    def test_final_report_refused_then_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            engine.run_pipeline(book)
            with self.assertRaises(ValueError):
                engine.final_report("CLM-0001")
            engine.approve_settlement("STL-CLM-0001", "Maya Fernwood")
            report = engine.final_report("CLM-0001")
            self.assertEqual(report["amount"], 1210.0)

    def test_final_report_without_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            book = build_demo_book()
            engine.save_book(book)
            engine.run_pipeline(book)
            with self.assertRaises(ValueError):
                engine.final_report("CLM-0005")  # denied: no settlement

    def test_get_assessment_missing_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            with self.assertRaises(KeyError):
                engine.get_assessment("CLM-NOPE")

    def test_pipeline_without_claims_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(tmp)
            with self.assertRaises(ValueError):
                engine.run_pipeline()


if __name__ == "__main__":
    unittest.main()
