# CLAUDE.md — DPDP Scout Backend

_See [/CLAUDE.md](/CLAUDE.md) for product context, roadmap, and business decisions._

## Platform Notes

- **Python 3.13** is the supported runtime. Tested and green on Python 3.13.3 / Windows 11.
- **spaCy 3.8.14** is pinned (not 3.7.5). spaCy 3.7.x has no pre-built wheel for Python 3.13 and fails to compile from source on Windows (requires LLVM/clang for `blis`). 3.8.x ships native wheels.
- **ASCII-only output in CLI scripts.** Windows uses cp1252 by default; Unicode characters like `→` or `⚡` cause `UnicodeEncodeError`. Use plain ASCII equivalents (`->`, `**`) in any `print()` output.
- **macOS setup** requires `brew install pkg-config cairo pango libffi` before `pip install` — `xhtml2pdf`'s `svglib` transitively depends on `pycairo`. Linux/Docker doesn't need this (libs typically present); Windows wheels avoid the issue.

## Commands

```bash
# Start Postgres (Docker)
docker compose up -d db

# Apply migrations (first time, or after pulling new migrations)
alembic upgrade head

# Install dependencies
pip install -r requirements.txt
python -m spacy download en_core_web_sm

# Run the API server (dev)
uvicorn app.api.main:app --reload --port 8000

# Run all tests
pytest tests/ -v

# Run a single test file
pytest tests/test_indian_recognizers.py -v

# Run the demo (no AWS credentials needed)
python demo_mock_scan.py

# Lint / format
ruff check .
black .
```

## Architecture

The scan pipeline flows through three layers:

### Scan Pipeline (`app/compliance/orchestrator.py`)
Five-step workflow: discover data stores → sample fields → classify PII → evaluate DPDP rules → score and return `ScanReport`. The orchestrator is the central coordinator; it calls the scanner, classifier, and rules engine in sequence.

### Scanner Layer (`app/scanners/`)
`BaseScanner` defines the interface: `list_data_stores()` and `sample_fields()`. `AwsScanner` implements it for S3, RDS, and DynamoDB using boto3. Adding support for a new cloud provider means subclassing `BaseScanner`.

### Classifier Layer (`app/classifiers/`)
Wraps Microsoft Presidio with **40 custom Indian PII recognizers** spanning identity, health, finance, identity-gaps, gazetteer (caste/religion/orientation/political/union), and context-required (biometric/genetic/DOB/children's data). See [`docs/RECOGNIZERS.md`](docs/RECOGNIZERS.md) for the full inventory, sensitivity tiers, score ladder, strip list, and standing rules. Two classification paths:
- `classify_sample()` — runs Presidio NLP over up to 100 sampled rows; per-value voting picks the dominant entity per column
- `classify_column_name()` — substring matching on hint dict; **longest-match-wins** (with iteration order as tiebreak)

Detection threshold: ≥30% match rate AND ≥50% confidence.

**Standing rules** documented in `docs/RECOGNIZERS.md` (read first if adding a new recognizer): checksum-tie rule (validate_result vs invalidate_result for shape overlaps), score floor against spaCy NER (~0.85), no bare-common-word name_hints, separator regex `[-:\s]*`, module-level pattern constants. The audit script at `scripts/audit_presidio_collisions.py` quantifies Presidio default collision rates — run it after Presidio bumps and before adding any bare-numeric Indian recognizer.

### Rules Engine (`app/compliance/dpdp_rules.py`)
**Nine DPDP Act rules** (and a 10th low-severity advisory), each mapping to a specific section of the Act. Severity: CRITICAL (−25 pts), HIGH (−10), MEDIUM (−3), LOW (−1). Score starts at 100; grade is A–F. The unencrypted-data and cross-border rules **bump from HIGH/MEDIUM to CRITICAL when SENSITIVE_PERSONAL findings are involved** — that's how health / biometric / children's-data findings escalate automatically. Full rule table in `docs/RECOGNIZERS.md`.

### API Layer (`app/api/main.py`)
Nine FastAPI endpoints (v0.4.0). Scans are kicked off via `POST /api/scans`, run in a `BackgroundTask`, and polled via `GET /api/scans/{scan_id}`. All state is persisted to Postgres. The Pydantic request/response models live in the same file.

Endpoints:
- `POST   /api/connections` — register a cross-account IAM role; returns external_id + CFN template URL
- `GET    /api/connections` — list connections for the default org
- `GET    /api/connections/{id}` — single connection + embedded scan history (cap 50); returns `role_arn`, `created_at`, `scans[]`
- `POST   /api/connections/{id}/verify` — test AssumeRole + GetCallerIdentity
- `DELETE /api/connections/{id}` — soft-delete (sets `deleted_at`); scan history preserved
- `GET    /api/connections/{id}/cloudformation` — serve the CFN YAML template
- `POST   /api/scans` — kick off a scan (connection_id required)
- `GET    /api/scans/{id}` — get scan status + full results
- `GET    /api/scans` — list scans for the default org
- `GET    /api/scans/{id}/pdf` — generate + stream PDF compliance report (completed scans only); returns `application/pdf` with `Content-Disposition: attachment`
- `GET    /api/health` — liveness check

### PDF Report Generation (`app/reports/`)
- `scan_report.py`: `generate_scan_pdf(scan: dict) -> bytes` — renders Jinja2 template → xhtml2pdf (ReportLab-based, pure Python)
- `templates/scan_report.html`: Cover page (score block, stats grid, metadata), Compliance Gaps section, PII Findings section, per-page footer via xhtml2pdf `@frame`
- **xhtml2pdf CSS constraints**: No `em` units (crashes `int()` in ReportLab) — use `pt`. No `display:inline-block`. No `float:right` inside tables. No spacer `<td>` that inherits `padding` wider than the cell's explicit width (causes negative `availWidth`). Stick to `pt`/`cm` units and simple table layouts.
- PDF generation is offloaded to a thread via `asyncio.to_thread()` (same pattern as scan orchestrator) to keep the FastAPI event loop unblocked.

### Database Layer (`app/db/`, `app/models/`, `alembic/`)
PostgreSQL via SQLAlchemy async (asyncpg). Two Alembic migrations shipped:
- `0001_initial_schema` — organizations, scans, findings, gaps, scanned_data_stores
- `0002_aws_connections` — aws_connections table, scan.connection_id FK

Lifespan hook creates a `"default"` organization row on first startup (upsert-style). All scan data, findings, and gaps survive server restarts.

### AWS Connection Flow
Customers deploy a CloudFormation stack (served by `GET /api/connections/{id}/cloudformation`) that creates a cross-account IAM role with an external_id in the trust policy. Scans AssumeRole into that role; no customer credentials are ever stored.

## Scan Pipeline — Async Architecture Note

`ScanOrchestrator.run_scan()` is a **synchronous** method (boto3 + spaCy are blocking). The
`_run_scan_task` background function wraps it in `asyncio.to_thread()` so the FastAPI event loop
stays responsive while the scan runs in a thread pool thread. Without this, polling requests
(`GET /api/scans/{id}`) would queue behind the scan and appear to "hang" for the scan's full
duration.

Structured lifecycle log lines emitted at INFO level:
- `scan.start` — task entry, with connection_id and sample_size
- `scan.connection_loaded` — role_arn and region confirmed
- `scan.orchestrator_start` — about to call run_scan in thread pool
- `scan.orchestrator_done` — run_scan returned; elapsed time, counts, score
- `scan.persist_start` — about to write to DB
- `scan.complete` — total wall-clock elapsed
- `scan.failed` — on any exception

Verified performance (20 PII rows, S3 + DynamoDB, ap-south-1):
- `scan.orchestrator_done elapsed=8.1s` — boto3 discovery + spaCy NER
- `scan.complete total_elapsed=11.0s` — includes DB persist
- Frontend wall-clock (POST → status=complete in React Query): **~19s**

## Current MVP Constraints

- **CORS**: configured for `http://localhost:3000` (frontend dev server). See `CORSMiddleware` block in `app/api/main.py`.
- **No auth**: all endpoints are unauthenticated (single default org).
- **RDS sampling is metadata-only**: actual table-row sampling is not implemented.
- **No Parquet/Avro parsing** for S3 objects — only structured text/CSV.
- **BackgroundTasks, not Celery**: scans run in `asyncio.to_thread()` via FastAPI BackgroundTasks. Production should migrate to Celery/Arq; do not add Redis to dev.

## Environment

Copy `.env.example` → `.env`. Required variables:

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Postgres connection string for the app |
| `TEST_DATABASE_URL` | Yes (tests) | Separate test DB — wiped between runs |
| `DPDP_SCOUT_AWS_ACCOUNT_ID` | **Yes** | Your AWS account ID. Embedded in the CloudFormation trust policy so the scanner role the customer deploys trusts YOUR account. The server refuses to start without this. For local dev use your sandbox account ID. |
| `AWS_DEFAULT_REGION` | No | Defaults to `ap-south-1` (Mumbai) |
| `DPDP_SCOUT_CFN_TEMPLATE_S3_URL` | No | S3 URL of the public CFN template — enables the Launch Stack URL in the connection response |
| `LOG_LEVEL` | No | Defaults to `INFO` |

AWS credentials for scanning come from the standard boto3 chain (env vars, `~/.aws/credentials`, instance profile) — never stored in the app.
