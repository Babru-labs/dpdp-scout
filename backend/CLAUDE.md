# CLAUDE.md — DPDP Scout Backend

_See [/CLAUDE.md](/CLAUDE.md) for product context, roadmap, and business decisions._

## Platform Notes

- **Python 3.13** is the supported runtime. Tested and green on Python 3.13.3 / Windows 11.
- **spaCy 3.8.14** is pinned (not 3.7.5). spaCy 3.7.x has no pre-built wheel for Python 3.13 and fails to compile from source on Windows (requires LLVM/clang for `blis`). 3.8.x ships native wheels.
- **ASCII-only output in CLI scripts.** Windows uses cp1252 by default; Unicode characters like `→` or `⚡` cause `UnicodeEncodeError`. Use plain ASCII equivalents (`->`, `**`) in any `print()` output.
- **macOS setup** requires `brew install pkg-config cairo pango libffi` before `pip install` — `xhtml2pdf`'s `svglib` transitively depends on `pycairo`. Linux/Docker doesn't need this (libs typically present); Windows wheels avoid the issue.

## Commands

```bash
# Start Postgres + Redis (from project root)
docker compose up -d

# Apply migrations (first time, or after pulling new migrations)
alembic upgrade head    # or: make migrate

# Install dependencies
pip install -r requirements.txt
python -m spacy download en_core_web_sm

# Local dev needs TWO terminals:
make dev        # terminal 1: uvicorn API on :8000
make worker     # terminal 2: Arq worker process (executes scans)

# Without the worker, POST /api/scans returns 200 but the scan never
# executes — it sits at status='running' until the janitor flips it
# to 'failed' after scan_timeout_seconds (default 10 min).

# Note: uvicorn --reload does NOT re-run the FastAPI lifespan on code
# changes. If you change lifespan code (e.g., adding a new resource
# like the Arq pool), kill the uvicorn process and restart with `make dev`.

# Run all tests
make test       # pytest tests/ --timeout=60 -q

# Run a single test file
pytest tests/test_indian_recognizers.py -v

# Run the demo (no AWS credentials needed)
make demo       # python demo_mock_scan.py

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

## Scan Pipeline — Worker + Heartbeat Architecture

Scans run in a **separate Arq worker process**, not in FastAPI BackgroundTasks. Two terminals
locally; in production this is two Procfile entries / two ECS services. The flow:

1. `POST /api/scans` validates the connection, creates the `Scan` row in `running` state,
   and enqueues `run_scan_job(scan_id, connection_id, sample_size)` in Redis.
   The HTTP response returns immediately — it's just an enqueue.
2. The Arq worker (`arq app.tasks.worker.WorkerSettings`) picks up the job and calls
   `_execute_scan` from `app/tasks/scan.py`. That function starts a heartbeat coroutine and
   then runs `ScanOrchestrator.run_scan()` (still sync — boto3 + spaCy are blocking) inside
   `asyncio.to_thread()`.
3. The **heartbeat task** updates `scans.heartbeat_at` every `scan_heartbeat_interval_seconds`
   (default 30s) using its own short-lived DB session, so heartbeat writes never block behind
   the orchestrator's transaction.
4. The **janitor cron** (`mark_stuck_scans_failed`, runs every minute) finds rows where
   `status='running'` AND `coalesce(heartbeat_at, started_at) < now - scan_timeout_seconds`
   and flips them to `failed` with `error_message='Scan timed out — no heartbeat for over Ns…'`.
   This is the only mechanism that recovers from a SIGKILL'd worker — the BackgroundTasks
   version had no recovery; scans just sat in `running` forever.
5. The **scheduler cron** (`enqueue_due_scans`, runs every minute) selects rows from
   `scan_schedules` where `paused=false AND deleted_at IS NULL AND next_run_at <= now`
   AND the parent connection is verified, creates a `Scan` row with
   `triggered_by='schedule'`, enqueues `run_scan_job`, and advances `next_run_at` strictly
   past `now` (no missed-run backfill). One schedule per connection; partial unique index
   enforces it. See `app/tasks/scheduler.py` and `app/services/schedule_advance.py`.

The `scans.triggered_by` column records which path created each scan: `'manual'` (user
clicked Run Scan), `'schedule'` (scheduler cron fire), or `'api'` (reserved for external
triggers — webhooks, CLI). Existing rows backfilled to `'manual'` via the column default
in migration 0007.

### Notifications (`app/notifications/`)

After a scan reaches a terminal status (`complete` or `failed`), `_execute_scan` calls
`dispatch_for_scan` (wrapped in a defensive try/except) which loads the org's enabled
notification channels and fans out per-event notifications. Three event types fire:

- `scan.completed` — every successful scan
- `scan.failed`    — every failed scan
- `compliance.score_changed` — when |score - prev_score| ≥ threshold (default 5,
  per-channel override via preference.config.threshold)

Two channel types: Slack (incoming webhook, Block Kit message) and Email (Resend or
StubSender). The `Channel` ABC in `app/notifications/channels.py` makes adding more
(Discord, Teams, generic webhook) a one-class subclass + a registry update in
`dispatch._instantiate_channel`.

Critical invariant: `dispatch_for_scan` NEVER raises. The scan record is committed
BEFORE dispatch runs, dispatch is wrapped in outer try/except, per-channel sends use
`asyncio.gather(return_exceptions=True)`, and the worker's hook itself has yet another
try/except as a final safety net. A flaky Slack webhook can't break scans for an org.

Channel CRUD lives at `/api/notifications/channels[+/preferences/{event}+/test]`.
Admin-only writes; viewer/member can read. Slack webhook URLs are masked on read
(`https://hooks.slack.com/services/T.../B.../****`) so secrets don't spray onto every
page load — admins re-paste the full URL when editing.

### Audit log (`app/audit/` + `app/api/routers/audit.py`)

Append-only `audit_events` table records auth, connection, scan, schedule, channel,
and system actions. `record_audit(...)` (in `app/audit/recorder.py`) is the single
write site — wired into UserManager hooks, every router mutation, the worker's
scan terminal paths, the janitor, and the scheduler. It supports two modes: atomic
(caller passes its session, atomic with the action) and standalone (opens its own
session). It NEVER raises — losing an audit event is preferable to losing the
underlying action.

System events (worker / scheduler / janitor) set `actor_user_id=NULL` and
`actor_label='system:worker' | 'system:scheduler' | 'system:janitor'` instead.
Slack webhook URLs are redacted in audit metadata to keep the audit log itself
secret-free.

`GET /api/audit` is read-only, viewer+, tenant-scoped, with cursor pagination
(uuid7 id doubles as cursor) and filters by category / event_type / actor /
resource / time range. The audit log UI lives at `/settings/audit`.

### Observability (`app/observability.py`)

Sentry SDK is initialized only when `SENTRY_DSN` is set — unset = no init call,
zero overhead. Both processes (api + worker) call `init_sentry(process=...)` so
events are tagged with `process=api` or `process=worker` for filtering. Backend
uses FastAPI / Starlette / SQLAlchemy integrations. Frontend uses
`@sentry/nextjs` with the same DSN-guard pattern; AuthProvider syncs the user
context on every login/logout.

## IP address semantics in audit logs

The `ip_address` field on audit_events is captured from the request's
X-Forwarded-For header (leftmost entry) when present, otherwise from the direct
client.host. This is "the IP the proxy reported" — it's a useful diagnostic
signal, not a security guarantee. A client behind a hostile proxy could spoof
XFF. In production, ensure your CDN/load-balancer overwrites XFF rather than
appending to it, and treat the IP as best-effort attribution rather than
authentication signal.

Why a worker instead of BackgroundTasks: a `uvicorn` restart (deploy, OOM, ctrl-C) used to
silently drop the in-flight coroutine. With Arq, the job stays in Redis until acknowledged;
worker restart picks it back up. SIGKILL of the worker mid-scan is recovered by the janitor.

Structured lifecycle log lines emitted at INFO level (from `app.tasks.scan`):
- `scan.start` — worker picked up the job
- `scan.connection_loaded` — role_arn and region confirmed
- `scan.orchestrator_start` — about to call run_scan in thread pool
- `scan.orchestrator_done` — run_scan returned; elapsed time, counts, score
- `scan.complete` — total wall-clock elapsed
- `scan.orchestrator_failed` — orchestrator raised; scan marked failed
- `scan.unhandled` — outer catch-all; scan marked failed via fresh session

Plus from `app.tasks.janitor`:
- `janitor.marked_failed scan_id=… last_heartbeat=… started_at=…` — per stuck scan flipped

Verified performance (20 PII rows, S3 + DynamoDB, ap-south-1) under the BackgroundTasks
implementation:
- `scan.orchestrator_done elapsed=8.1s` — boto3 discovery + spaCy NER
- `scan.complete total_elapsed=11.0s` — includes DB persist
- Frontend wall-clock (POST → status=complete in React Query): **~19s**

The worker adds Redis enqueue/dequeue overhead (~5ms each way) — negligible vs. the scan's
seconds-to-minutes runtime.

## Current MVP Constraints

- **CORS**: configured for `http://localhost:3000` (frontend dev server). See `CORSMiddleware` block in `app/api/main.py`.
- **No auth**: all endpoints are unauthenticated (single default org).
- **RDS sampling is metadata-only**: actual table-row sampling is not implemented.
- **No Parquet/Avro parsing** for S3 objects — only structured text/CSV.
- **No retry on transient failures**: `WorkerSettings.max_tries = 1`. A flaky AssumeRole kills the scan; the user retries from the UI. Adding `max_tries=2` is one line but masks real errors — defer until we have classified failure types.
- **Worker must be running**: if the worker is down, POST /api/scans returns 200 (job enqueued in Redis) but nothing executes until the worker comes back. Janitor catches anything stuck longer than `scan_timeout_seconds` (default 10 min).

## Environment

Copy `.env.example` → `.env`. Required variables:

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Postgres connection string for the app |
| `TEST_DATABASE_URL` | Yes (tests) | Separate test DB — wiped between runs |
| `REDIS_URL` | Yes | Redis URL for the Arq job queue. Defaults to `redis://localhost:6379/0`. The API fails fast at boot if Redis is unreachable (clearer signal than dropping enqueue calls silently). |
| `DPDP_SCOUT_AWS_ACCOUNT_ID` | **Yes** | Your AWS account ID. Embedded in the CloudFormation trust policy so the scanner role the customer deploys trusts YOUR account. The server refuses to start without this. For local dev use your sandbox account ID. |
| `AWS_DEFAULT_REGION` | No | Defaults to `ap-south-1` (Mumbai) |
| `DPDP_SCOUT_CFN_TEMPLATE_S3_URL` | No | S3 URL of the public CFN template — enables the Launch Stack URL in the connection response |
| `SCAN_TIMEOUT_SECONDS` | No | How long a scan can go without a heartbeat before the janitor flips it to failed. Default 600 (10 min). |
| `SCAN_HEARTBEAT_INTERVAL_SECONDS` | No | How often the worker bumps `scans.heartbeat_at`. Default 30. Must be much smaller than `SCAN_TIMEOUT_SECONDS`. |
| `JANITOR_INTERVAL_SECONDS` | No | Doc value matching the cron cadence. The cron itself is minute-grained, set in `app/tasks/worker.py`. |
| `LOG_LEVEL` | No | Defaults to `INFO` |

AWS credentials for scanning come from the standard boto3 chain (env vars, `~/.aws/credentials`, instance profile) — never stored in the app.
