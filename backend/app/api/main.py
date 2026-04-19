"""
FastAPI app — DPDP Scout scan endpoints.

Endpoints:
  POST /api/scans              — kick off a scan
  GET  /api/scans/{id}         — get scan status + results
  GET  /api/scans              — list all scans (dashboard)
  GET  /api/health

Scans run as FastAPI BackgroundTasks (sync orchestrator blocks event loop — acceptable
for MVP; migrate to Celery/Arq before production).
"""
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import uuid6
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.compliance.orchestrator import ScanOrchestrator, ScanReport
from app.db.session import async_session_factory, get_db, get_session
from app.models import Gap, Organization, Scan, ScannedDataStore, Finding
from app.scanners.aws_scanner import AWSCredentials, AWSScanner


# ---------------------------------------------------------------------------
# Lifespan — create default org once at startup
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with get_session() as session:
        result = await session.execute(
            select(Organization).where(Organization.name == "default", Organization.not_deleted())
        )
        org = result.scalar_one_or_none()
        if not org:
            org = Organization(name="default")
            session.add(org)
            await session.commit()
        app.state.default_org_id = org.id
    yield


app = FastAPI(
    title="DPDP Scout",
    description="DPDP Act compliance scanning for Indian tech companies.",
    version="0.2.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Request / response schemas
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
async def start_scan(
    request: StartScanRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Kick off a scan. Returns immediately; poll GET /api/scans/{scan_id}."""
    scan_id = uuid6.uuid7()
    scan = Scan(
        id=scan_id,
        org_id=app.state.default_org_id,
        status="running",
        started_at=datetime.utcnow(),
        errors=[],
    )
    db.add(scan)
    await db.commit()

    background_tasks.add_task(_run_scan_task, scan_id, request)

    return ScanResponse(
        scan_id=str(scan_id),
        status="running",
        message="Scan started. Poll GET /api/scans/{scan_id} for results.",
    )


@app.get("/api/scans/{scan_id}")
async def get_scan(scan_id: str, db: AsyncSession = Depends(get_db)):
    uid = _parse_uuid(scan_id)
    scan = await db.scalar(
        select(Scan)
        .options(
            selectinload(Scan.findings).selectinload(Finding.data_store),
            selectinload(Scan.gaps),
            selectinload(Scan.data_stores),
        )
        .where(Scan.id == uid, Scan.not_deleted())
    )
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    if scan.status == "running":
        return {"scan_id": scan_id, "status": "running"}
    if scan.status == "failed":
        return {"scan_id": scan_id, "status": "failed", "errors": scan.errors}
    return _serialize_scan(scan)


@app.get("/api/scans")
async def list_scans(db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(Scan)
        .where(Scan.org_id == app.state.default_org_id, Scan.not_deleted())
        .order_by(Scan.started_at.desc())
    )
    return [
        {
            "scan_id": str(s.id),
            "status": s.status,
            "started_at": s.started_at.isoformat(),
            "compliance_score": s.compliance_score,
            "compliance_grade": s.compliance_grade,
        }
        for s in rows
    ]


# ---------------------------------------------------------------------------
# Background task
# ---------------------------------------------------------------------------
async def _run_scan_task(scan_id: uuid.UUID, request: StartScanRequest):
    async with get_session() as session:
        try:
            creds = AWSCredentials(
                access_key_id=request.aws_credentials.access_key_id,
                secret_access_key=request.aws_credentials.secret_access_key,
                session_token=request.aws_credentials.session_token,
                region=request.aws_credentials.region,
            )
            scanner = AWSScanner(credentials=creds)
            orchestrator = ScanOrchestrator(sample_size=request.sample_size)
            # run_scan is synchronous — blocks the event loop (acceptable for MVP)
            report = orchestrator.run_scan(scanner, scan_id=str(scan_id))
            await _persist_report(session, scan_id, report)
        except Exception:
            import traceback
            traceback.print_exc()
            scan = await session.get(Scan, scan_id)
            if scan:
                scan.status = "failed"
                await session.commit()


async def _persist_report(session: AsyncSession, scan_id: uuid.UUID, report: ScanReport):
    scan = await session.get(Scan, scan_id)
    if not scan:
        return

    # Persist data stores and build identifier -> DB row map for finding FKs
    store_map: dict[str, ScannedDataStore] = {}
    for ds in report.data_stores:
        db_store = ScannedDataStore(
            scan_id=scan_id,
            store_type=ds.store_type.value,
            identifier=ds.identifier,
            display_name=ds.display_name,
            region=ds.region,
            is_encrypted=ds.is_encrypted,
            is_publicly_accessible=ds.is_publicly_accessible,
            store_metadata=ds.metadata,
            discovered_at=ds.discovered_at,
        )
        session.add(db_store)
        store_map[ds.identifier] = db_store

    await session.flush()  # materialise IDs before findings reference them

    for f in report.findings:
        db_store = store_map.get(f.data_store.identifier)
        if db_store:
            session.add(Finding(
                scan_id=scan_id,
                data_store_id=db_store.id,
                field_name=f.field_name,
                entity_type=f.entity_type,
                confidence=f.confidence,
                sensitivity=f.sensitivity,
                estimated_records=f.estimated_records,
                evidence=f.evidence,
            ))

    for g in report.gaps:
        session.add(Gap(
            scan_id=scan_id,
            rule_id=g.rule_id,
            title=g.title,
            description=g.description,
            dpdp_citation=g.dpdp_citation,
            severity=g.severity.value,
            affected_resources=g.affected_resources,
            remediation=g.remediation,
            evidence=g.evidence,
        ))

    scan.status = "complete"
    scan.completed_at = report.completed_at
    scan.compliance_score = report.compliance_score.score
    scan.compliance_grade = report.compliance_score.grade
    scan.compliance_summary = report.compliance_score.summary
    scan.data_stores_scanned = report.data_stores_scanned
    scan.errors = [e.model_dump() for e in report.errors]

    await session.commit()


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------
def _parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid scan ID format")


def _serialize_scan(scan: Scan) -> dict:
    return {
        "scan_id": str(scan.id),
        "status": "complete",
        "started_at": scan.started_at.isoformat(),
        "completed_at": scan.completed_at.isoformat(),
        "duration_seconds": (scan.completed_at - scan.started_at).total_seconds(),
        "compliance_score": {
            "score": scan.compliance_score,
            "grade": scan.compliance_grade,
            "summary": scan.compliance_summary,
        },
        "summary": {
            "data_stores_scanned": scan.data_stores_scanned,
            "findings_count": len(scan.findings),
            "gaps_count": len(scan.gaps),
            "critical_gaps": sum(1 for g in scan.gaps if g.severity == "critical"),
            "high_gaps": sum(1 for g in scan.gaps if g.severity == "high"),
        },
        "findings": [
            {
                "store": f.data_store.display_name,
                "store_type": f.data_store.store_type,
                "field": f.field_name,
                "entity_type": f.entity_type,
                "sensitivity": f.sensitivity,
                "confidence": round(f.confidence, 2),
                "evidence": f.evidence,
            }
            for f in scan.findings
        ],
        "gaps": [
            {
                "rule_id": g.rule_id,
                "title": g.title,
                "description": g.description,
                "dpdp_citation": g.dpdp_citation,
                "severity": g.severity,
                "affected_resources": g.affected_resources,
                "remediation": g.remediation,
            }
            for g in scan.gaps
        ],
        "errors": scan.errors,
    }
