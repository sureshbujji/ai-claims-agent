"""REST API (stdlib http.server) + light-theme HTML admin console."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .config import Config
from .engine import Engine


def build_report_payload(engine: Engine) -> dict:
    state = engine.state_store.load(default={}) or {}
    report = state.get("last_report")
    if report is None:
        report = engine.run_pipeline()
    return report


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Claims Agent — Admin Console</title>
<style>
body{font-family:system-ui,sans-serif;background:#f7f7f5;color:#1c1c1c;max-width:960px;margin:0 auto;padding:24px}
h1{font-size:24px}h2{font-size:18px;border-bottom:1px solid #ddd;padding-bottom:4px}
.card{background:#fff;border:1px solid #e2e2e2;border-radius:8px;padding:16px;margin:12px 0}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #e2e2e2;padding:6px 8px;text-align:left;font-size:14px}
th{background:#f0f0ee}.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px}
.staged{background:#fff3cd}.approved{background:#d1ecf1}.paid{background:#d4edda}.rejected{background:#f8d7da}
.fast_track{background:#d4edda}.standard{background:#d1ecf1}.investigation{background:#fff3cd}.siu_referral{background:#f8d7da}.denied{background:#e2e3e5}
button{padding:6px 12px;border:1px solid #ccc;border-radius:6px;background:#fff;cursor:pointer}
pre{white-space:pre-wrap;font-size:13px}
</style></head><body>
<h1>Claims Agent — Admin Console</h1>
<p>Demo data is fictional (Harborline Mutual). Settlements need explicit human approval; nothing is auto-paid.</p>
<div id="app">Loading…</div>
<script>
async function load(){const r=await fetch('/api/report');const d=await r.json();
const s=d.stats;
let h='';
h+='<div class="card"><h2>Overview</h2><p>'+s.claims+' claims · '+s.policies+' policies</p><p>'+(d.summary||'')+'</p></div>';
h+='<div class="card"><h2>Triage routes</h2><table><tr><th>Route</th><th>Claims</th></tr>'+Object.entries(s.routes).map(([k,v])=>'<tr><td>'+k+'</td><td>'+v+'</td></tr>').join('')+'</table></div>';
h+='<div class="card"><h2>Assessments</h2><table><tr><th>Claim</th><th>Route</th><th>Fraud</th><th>Reserve</th><th>Settlement</th></tr>'+d.assessments.map(a=>'<tr><td>'+a.claim_id+'</td><td><span class="badge '+(a.triage?a.triage.route:'')+'">'+(a.triage?a.triage.route:'—')+'</span></td><td>'+(a.fraud?a.fraud.risk_score:'—')+'</td><td>'+(a.reserve?'$'+a.reserve.point.toLocaleString():'—')+'</td><td>'+(a.settlement_id||'—')+'</td></tr>').join('')+'</table></div>';
h+='<div class="card"><h2>Settlements</h2>'+d.settlements.map(x=>'<p><span class="badge '+x.status+'">'+x.status+'</span> <b>'+x.settlement_id+'</b> — $'+x.amount.toLocaleString()+' for '+x.claim_id+(x.approved_by?' (approved by '+x.approved_by+')':'')+'</p>').join('')+'</div>';
h+='<div class="card"><h2>Alerts</h2>'+(d.alerts.length?d.alerts.map(a=>'<p>['+a.severity+'] '+a.message+'</p>').join(''):'<p>No alerts fired.</p>')+'</div>';
document.getElementById('app').innerHTML=h;}
load();
</script></body></html>
"""


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean
            pass

        def _json(self, payload, status=200):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path == "/":
                    body = PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/report":
                    self._json(build_report_payload(engine))
                elif path == "/api/claims":
                    book = engine.load_book()
                    self._json([c.to_dict() for c in book.claims])
                elif path == "/api/settlements":
                    self._json([s.to_dict() for s in engine.list_settlements()])
                elif path == "/api/alerts":
                    self._json(engine.list_alerts())
                elif path == "/api/audit":
                    self._json(engine.audit.read_all())
                else:
                    self._json({"error": "not found"}, status=404)
            except Exception as exc:  # noqa: BLE001 - surface as JSON error
                self._json({"error": str(exc)}, status=500)

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                self._json({"error": "invalid JSON body"}, status=400)
                return
            try:
                if path == "/api/settlements/approve":
                    rec = engine.approve_settlement(
                        body["settlement_id"], body["approver"]
                    )
                    self._json(rec.to_dict())
                elif path == "/api/settlements/pay":
                    rec = engine.pay_settlement(
                        body["settlement_id"], body.get("actor", "api")
                    )
                    self._json(rec.to_dict())
                elif path == "/api/analyze":
                    report = engine.run_pipeline()
                    self._json(report)
                else:
                    self._json({"error": "not found"}, status=404)
            except (KeyError, ValueError) as exc:
                self._json({"error": str(exc)}, status=400)
            except Exception as exc:  # noqa: BLE001
                self._json({"error": str(exc)}, status=500)

    return Handler


def serve(config: Config) -> ThreadingHTTPServer:
    engine = Engine(config)
    server = ThreadingHTTPServer(
        (config.api_host, config.api_port), make_handler(engine)
    )
    print(f"Serving claims-agent console at http://{config.api_host}:{config.api_port}/")
    return server
