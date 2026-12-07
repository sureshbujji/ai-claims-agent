"""Tests for the API: stdlib http.server + HTML admin console."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from claimsagent.api import make_handler, serve
from claimsagent.config import Config
from claimsagent.demo import run_demo
from claimsagent.engine import Engine


class TestApi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        run_demo(self.tmp)
        config = Config.from_env(data_dir=self.tmp, api_port=0)
        self.server = serve(config)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, resp.read().decode()

    def _post(self, path, payload):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())

    def test_root_serves_console(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("Claims Agent", body)
        self.assertIn("Harborline Mutual", body)

    def test_report_endpoint(self):
        status, body = self._get("/api/report")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["stats"]["claims"], 40)

    def test_claims_endpoint(self):
        status, body = self._get("/api/claims")
        data = json.loads(body)
        self.assertEqual(len(data), 40)

    def test_settlements_endpoint(self):
        status, body = self._get("/api/settlements")
        data = json.loads(body)
        self.assertGreater(len(data), 0)
        self.assertTrue(all(s["status"] == "staged" for s in data))

    def test_alerts_endpoint(self):
        status, body = self._get("/api/alerts")
        data = json.loads(body)
        self.assertIsInstance(data, list)

    def test_audit_endpoint(self):
        status, body = self._get("/api/audit")
        data = json.loads(body)
        self.assertGreater(len(data), 0)

    def test_unknown_path_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)

    def test_approve_via_api(self):
        status, data = self._post(
            "/api/settlements/approve",
            {"settlement_id": "STL-CLM-0001", "approver": "Maya Fernwood"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "approved")

    def test_approve_unknown_returns_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(
                "/api/settlements/approve",
                {"settlement_id": "STL-NOPE", "approver": "Tester"},
            )
        self.assertEqual(ctx.exception.code, 400)

    def test_pay_via_api_after_approve(self):
        self._post(
            "/api/settlements/approve",
            {"settlement_id": "STL-CLM-0001", "approver": "Maya Fernwood"},
        )
        status, data = self._post(
            "/api/settlements/pay",
            {"settlement_id": "STL-CLM-0001", "actor": "Maya Fernwood"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "paid")


if __name__ == "__main__":
    unittest.main()
