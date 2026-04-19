"""
FastAPI app exposing scan endpoints.

MVP endpoints:
  POST /api/scans              — kick off a scan
  GET  /api/scans/{id}         — get scan status + results
  GET  /api/scans              — list all scans (for dashboard)
  GET  /api/health

In production, add:
  - OAuth/JWT auth (Supabase Auth, Clerk, or Auth0)
  - Multi-tenant scoping
  - Background queue (Celery/Arq/RQ) so scans don't block
  - Webhook callbacks when scan completes
"""
import uuid
from datetime import datetime
from typing import Dict

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field

from app.scanners.aws_scanner import AWSCredentials, AWSScanner
from app.compliance.orchestrator import ScanOrchestrator, ScanReport

app = FastAPI(
    title="DPDP Scout",
    description="DPDP Act compliance scanning for Indian tech companies.",
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# In-memory store for MVP. Replace with Postgres ASAP.
# ---------------------------------------------------------------------------
SCANS: Dict[str, ScanReport] = {}
SCAN_STATUS: Dict[str, str] = {}  # scan_id -> "running" | "complete" | "failed"


# ---------------------------------------------------------------------------
# Request/response schemas
# ---------------------------------------------------------------------------
class AWSCredentialsInput(BaseModel):
    access_key_id: str = Field(..., description="AWS access key ID")
    secret_access_key: str = Field(..., description="AWS secret access key")
    session_token: str | None = Field(None, description="Optional session token")
    region: str = Field("ap-south-1", description="AWS region")


class StartScanRequest(BaseModel):
    aws_credentials: AWSCredentialsInput
    sample_size: int = Field(100, ge=10, le=1000)


class ScanResponse(BaseModel):
    scan_id: str
    status: str
    message: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.utcnow().isoformat()}


@app.post("/api/scans", response_model=ScanResponse)
def start_scan(request: StartScanRequest, background_tasks: BackgroundTasks):
    """
    Kick off a scan. Returns immediately with a scan_id; poll GET /api/scans/{id}.
    """
    scan_id = str(uuid.uuid4())
    SCAN_STATUS[scan_id] = "running"

    # In production: enqueue to Celery/Arq/RQ instead of BackgroundTasks
    background_tasks.add_task(_run_scan_task, scan_id, request)

    return ScanResponse(
        scan_id=scan_id,
        status="running",
        message="Scan started. Poll GET /api/scans/{scan_id} for results.",
    )


@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: str):
    status = SCAN_STATUS.get(scan_id)
    if not status:
        raise HTTPException(status_code=404, detail="Scan not found")

    if status == "running":
        return {"scan_id": scan_id, "status": "running"}
    elif status == "failed":
        return {"scan_id": scan_id, "status": "failed"}
    elif status == "complete":
        report = SCANS[scan_id]
        return _serialize_report(report)


@app.get("/api/scans")
def list_scans():
    return [
        {
            "scan_id": sid,
            "status": SCAN_STATUS[sid],
            "started_at": SCANS[sid].started_at.isoformat() if sid in SCANS else None,
        }
        for sid in SCAN_STATUS
    ]


# ---------------------------------------------------------------------------
# Background task
# ---------------------------------------------------------------------------
def _run_scan_task(scan_id: str, request: StartScanRequest):
    try:
        creds = AWSCredentials(
            access_key_id=request.aws_credentials.access_key_id,
            secret_access_key=request.aws_credentials.secret_access_key,
            session_token=request.aws_credentials.session_token,
            region=request.aws_credentials.region,
        )
        scanner = AWSScanner(credentials=creds)
        orchestrator = ScanOrchestrator(sample_size=request.sample_size)
        report = orchestrator.run_scan(scanner, scan_id=scan_id)
        SCANS[scan_id] = report
        SCAN_STATUS[scan_id] = "complete"
    except Exception as e:
        import traceback
        traceback.print_exc()
        SCAN_STATUS[scan_id] = "failed"


def _serialize_report(report: ScanReport) -> dict:
    """Convert the dataclass tree to JSON-serializable dict."""
    return {
        "scan_id": report.scan_id,
        "status": "complete",
        "started_at": report.started_at.isoformat(),
        "completed_at": report.completed_at.isoformat(),
        "duration_seconds": (report.completed_at - report.started_at).total_seconds(),
        "compliance_score": {
            "score": report.compliance_score.score,
            "grade": report.compliance_score.grade,
            "summary": report.compliance_score.summary,
        },
        "summary": {
            "data_stores_scanned": report.data_stores_scanned,
            "findings_count": len(report.findings),
            "gaps_count": len(report.gaps),
            "critical_gaps": sum(1 for g in report.gaps if g.severity == "critical"),
            "high_gaps": sum(1 for g in report.gaps if g.severity == "high"),
        },
        "findings": [
            {
                "store": f.data_store.display_name,
                "store_type": f.data_store.store_type.value,
                "field": f.field_name,
                "entity_type": f.entity_type,
                "sensitivity": f.sensitivity,
                "confidence": round(f.confidence, 2),
                "evidence": f.evidence,
            }
            for f in report.findings
        ],
        "gaps": [
            {
                "rule_id": g.rule_id,
                "title": g.title,
                "description": g.description,
                "dpdp_citation": g.dpdp_citation,
                "severity": g.severity.value,
                "affected_resources": g.affected_resources,
                "remediation": g.remediation,
            }
            for g in report.gaps
        ],
        "errors": report.errors,
    }
