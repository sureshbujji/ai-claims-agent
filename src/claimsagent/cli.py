"""CLI: intake / triage / coverage / approve / settle / report / serve /
demo / eval.

Usage (from the project root):
    PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-demo demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .api import serve
from .config import Config
from .demo import print_report, run_demo
from .engine import Engine


def _engine(args) -> Engine:
    return Engine(Config.from_env(data_dir=args.data_dir))


def _print_json(payload) -> None:
    print(json.dumps(payload, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="claimsagent", description="Claims agent CLI")
    parser.add_argument("--data-dir", required=True, help="explicit data directory")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("intake", help="ingest an FNOL file (JSONL claims or JSON book)")
    p.add_argument("file")

    p = sub.add_parser("triage", help="run the full pipeline (or one claim)")
    p.add_argument("--claim-id", default=None)

    p = sub.add_parser("coverage", help="show the coverage decision for a claim")
    p.add_argument("claim_id")

    p = sub.add_parser("approve", help="approve a staged settlement")
    p.add_argument("settlement_id")
    p.add_argument("--approver", required=True)

    p = sub.add_parser("settle", help="simulate paying an approved settlement")
    p.add_argument("settlement_id")
    p.add_argument("--actor", default="cli")

    p = sub.add_parser("report", help="final settlement report for a claim, or book summary")
    p.add_argument("--claim-id", default=None)

    sub.add_parser("serve", help="start the REST API + admin console")
    sub.add_parser("demo", help="run the fictional Harborline Mutual demo")
    sub.add_parser("eval", help="run the golden eval")

    args = parser.parse_args(argv)

    if args.command == "eval":
        import importlib.util

        eval_path = Path(__file__).resolve().parents[2] / "eval" / "golden_eval.py"
        spec = importlib.util.spec_from_file_location("golden_eval", eval_path)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module.main()

    if args.command == "demo":
        report = run_demo(args.data_dir)
        print_report(report)
        return 0

    engine = _engine(args)

    if args.command == "intake":
        try:
            book = engine.ingest_file(args.file)
        except Exception as exc:  # noqa: BLE001 - surface intake errors plainly
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"Ingested into book: {len(book.policies)} policies, "
            f"{len(book.claims)} claims from {args.file}"
        )
        return 0

    if args.command == "triage":
        try:
            report = engine.run_pipeline()
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if args.claim_id:
            match = [
                a
                for a in report["assessments"]
                if a["claim_id"] == args.claim_id
            ]
            if not match:
                print(f"error: no claim {args.claim_id!r}", file=sys.stderr)
                return 1
            _print_json(match[0])
        else:
            _print_json(report["stats"])
        return 0

    if args.command == "coverage":
        try:
            assessment = engine.get_assessment(args.claim_id)
        except KeyError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if assessment.coverage is None:
            print(f"error: no coverage decision for {args.claim_id!r}", file=sys.stderr)
            return 1
        _print_json(assessment.coverage.to_dict())
        return 0

    if args.command == "approve":
        try:
            settlement = engine.approve_settlement(args.settlement_id, args.approver)
        except (KeyError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Approved {settlement.settlement_id} by {settlement.approved_by}")
        return 0

    if args.command == "settle":
        try:
            settlement = engine.pay_settlement(args.settlement_id, args.actor)
        except (KeyError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"Paid (simulated, audited) {settlement.settlement_id} "
            f"${settlement.amount:,.2f}"
        )
        return 0

    if args.command == "report":
        if args.claim_id:
            try:
                _print_json(engine.final_report(args.claim_id))
            except (KeyError, ValueError) as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
        else:
            state = engine.state_store.load(default={}) or {}
            report = state.get("last_report") or {}
            _print_json(report.get("stats", {}))
        return 0

    if args.command == "serve":
        server = serve(engine.config)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down.")
        return 0

    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
