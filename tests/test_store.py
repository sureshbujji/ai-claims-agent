"""Tests for store: atomic JSON store + append-only audit log."""

import json
import tempfile
import unittest
from pathlib import Path

from claimsagent.store import AuditLog, JsonStore


class TestJsonStore(unittest.TestCase):
    def test_save_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "state.json")
            store.save({"a": 1, "b": [1, 2, 3]})
            self.assertEqual(store.load(), {"a": 1, "b": [1, 2, 3]})

    def test_load_missing_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "missing.json")
            self.assertIsNone(store.load())
            self.assertEqual(store.load(default={}), {})

    def test_corrupt_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                JsonStore(path).load()

    def test_save_creates_parent_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "nested" / "deep" / "state.json")
            store.save({"ok": True})
            self.assertTrue((Path(tmp) / "nested" / "deep" / "state.json").exists())


class TestAuditLog(unittest.TestCase):
    def test_append_read_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = AuditLog(Path(tmp) / "audit.jsonl")
            self.assertEqual(log.count(), 0)
            first = log.append({"action": "ingest", "claims": 3})
            second = log.append({"action": "pipeline", "claims": 3})
            self.assertEqual(first["seq"], 1)
            self.assertEqual(second["seq"], 2)
            self.assertEqual(log.count(), 2)
            entries = log.read_all()
            self.assertEqual(entries[0]["action"], "ingest")
            self.assertEqual(entries[1]["action"], "pipeline")

    def test_read_missing_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(AuditLog(Path(tmp) / "nope.jsonl").read_all(), [])

    def test_entries_are_valid_json_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            log = AuditLog(path)
            log.append({"action": "approve", "settlement_id": "STL-1"})
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["settlement_id"], "STL-1")


if __name__ == "__main__":
    unittest.main()
