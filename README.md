# ai-claims-agent

A production-grade insurance claims automation platform. Given first-notice-
of-loss (FNOL) claims and a book of policies, it validates intake, extracts
structured fields from claim documents, determines coverage by rule,
scores fraud signals, estimates reserves from severity ranges and
historical analogs, routes each claim for triage, and stages settlements
behind an explicit human approval gate.

**All demo data is fictional.** The demo insurer "Harborline Mutual" is
invented; claimants, policies and amounts are synthetic. This is a demo
with synthetic data, not real insurance advice — never point it at real
claim records without checking your data-handling obligations first.

Stdlib-only Python 3.12 — no third-party dependencies.

## What it does

- **Intake** FNOL claims (JSONL or JSON) with strict validation. A file is
  wholesale-rejected on any invalid record, and the error names the bad
  line and field. Duplicate claim ids are rejected; business duplicates
  (same policy + claimant + loss date + amount) are flagged, not rejected.
  Completeness is scored 0.0–1.0 over six fields.
- **Documents**: classifies claim documents (repair estimate, police
  report, medical bill, photos report, invoice) by keyword scoring and
  extracts structured fields from free text — amounts, dates, parties,
  vendors, reference numbers — with a deterministic offline extractor.
- **Coverage**: policy lookup and rule-based determination — covered
  amount, deductible, limits, and named exclusions (flood, earthquake,
  wear and tear, intentional damage, unlicensed driver, commercial use).
  Honestly abstains (`insufficient_data`) when the policy or facts are
  missing. An LLM provider may suggest a reading; rules decide.
- **Fraud signals**: rule-based red-flag scoring — duplicate billing
  across claims, timeline inconsistencies, claim velocity, amounts just
  under round thresholds, repair-shop concentration, amount spikes vs
  peer medians, late reporting, low completeness — into a 0–100 risk
  score with named signals. A high score never auto-denies a claim.
- **Reserve estimation**: severity-based reserve ranges, with the point
  estimate moved to the median of peer claims' covered amounts when
  enough historical analogs exist.
- **Triage routing**: fast-track / standard / investigation / SIU-referral
  / denied, from coverage, fraud score, reserve size and completeness.
- **Settlement**: covered amount − deductible − depreciation, capped at
  the policy limit. Every settlement is created `staged`; only an
  explicit `approve()` with a named approver moves it to `approved`;
  paying is simulated and append-only audited — nothing is ever
  auto-executed or auto-paid. A final settlement report is refused while
  the settlement is still staged.
- **Alerts** on threshold breaches (high fraud score, reserve above the
  policy limit, SLA aging) with severity and persisted cooldowns, so a
  second identical run fires 0 alerts.
- **Serve** a stdlib REST API + light-theme HTML admin console (routes,
  assessments, settlements, alerts, audit trail).

## Architecture

```
src/claimsagent/
├── config.py          explicit kwargs > AI_CLAIMS_AGENT_* env vars; explicit data_dir only
├── models.py          Policy, Claim, ClaimDocument, ClaimBook, CoverageDecision,
│                      FraudAssessment, ReserveEstimate, TriageDecision,
│                      Settlement, Alert, ClaimAssessment (all JSON-serializable)
├── intake.py          FNOL validation (wholesale-reject, names the bad field),
│                      duplicate detection, completeness scoring
├── documents.py       keyword document classification + deterministic regex extraction
├── coverage.py        policy lookup, period check, exclusion matching, limit/deductible math
├── fraud.py           rule-based red-flag scoring (0-100), rules decide
├── reserve.py         severity ranges + historical-analog median point estimate
├── triage.py          fast_track / standard / investigation / siu_referral / denied
├── settlement.py      settlement math + approval gate (staged → approved → paid)
├── alerts.py          threshold rules, severity, persisted cooldowns
├── providers.py       LLMProvider protocol; deterministic offline FakeProvider;
│                      OpenAI-compatible adapter via env only (never used by tests/demo)
├── store.py           atomic JSON store + append-only JSONL audit log
├── engine.py          orchestrates intake → documents → coverage → fraud → reserve
│                      → triage → settlement staging → alerts; persists state + audit
├── demo.py            fictional Harborline Mutual book (40 claims, 20 policies)
├── api.py             stdlib http.server REST API + HTML admin console
└── cli.py             intake / triage / coverage / approve / settle / report /
                       serve / demo / eval
eval/golden_eval.py    17 deterministic checks with hand-computed expectations
examples/              small fictional Harborline FNOL sample (JSONL)
tests/                 unittest, one file per module
```

## How to run

```bash
# Demo (fictional Harborline Mutual book, 40 claims)
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-demo demo

# Your own FNOL file (JSONL claims, or a JSON book with policies + claims)
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data intake examples/harborline_sample.jsonl
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data triage
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data coverage CLM-S1
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data approve STL-CLM-S1 --approver "Your Name"
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data settle STL-CLM-S1 --actor "Your Name"
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data report --claim-id CLM-S1

# Admin console (http://127.0.0.1:8080/)
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-data serve

# Golden eval
PYTHONPATH=src python3 -m claimsagent --data-dir /tmp/ca-eval eval
```

Configuration is explicit kwargs > `AI_CLAIMS_AGENT_*` env vars. The data
directory is explicit-only (`--data-dir` or `AI_CLAIMS_AGENT_DATA_DIR`);
the code never writes to your home directory or any implicit path.

## Test results

Run with `PYTHONPATH=src python3 -m unittest discover -s tests -t .`
(Python 3.12.3, stdlib unittest). All suites passing:

| Suite | Tests |
|---|---|
| test_config | 8 |
| test_models | 11 |
| test_store | 7 |
| test_intake | 23 |
| test_documents | 18 |
| test_coverage | 10 |
| test_fraud | 14 |
| test_reserve | 8 |
| test_triage | 11 |
| test_settlement | 16 |
| test_providers | 9 |
| test_alerts | 10 |
| test_engine | 15 |
| test_demo | 7 |
| test_api | 10 |
| test_cli | 12 |
| **Total** | **189** |

Golden eval: **17/17 passed**
(`PYTHONPATH=src python3 eval/golden_eval.py` — checks include the clean
claim fast-tracking with a $1,210.00 settlement, duplicate billing scoring
70 and routing to investigation, the flood exclusion denying with the
exclusion cited, a missing policy abstaining, the approval gate holding
then paying with an audit entry, the final report refused while staged,
cooldown suppressing a re-fire, strict intake rejecting a bad record
naming the field, duplicate detection, document classification and
extraction, the reserve analog median, velocity and late-reporting
signals, and settlement math with depreciation.)

## Demo verification

`--data-dir /tmp/ca-demo demo` produces: 40 claims / 20 policies; triage
routes **fast-track 11, standard 20, investigation 8, denied 1**; coverage
denied 1, abstained 1; high fraud score (≥60) on 4 claims; **31 settlements
staged totalling $107,430.99**; **5 alerts fired** (4 fraud-score, 1 reserve
breach: CLM-0023 reserve point $42,500.00 above its $25,000.00 policy
limit). Top fraud score: **CLM-0008 at 80** (duplicate billing + velocity
+ shop concentration); CLM-0002 scores 70 (duplicate billing + just under
the $5,000 threshold + shop concentration). The demo is seeded, so the
same output repeats across fresh data directories.

## License

MIT — see `LICENSE`.
