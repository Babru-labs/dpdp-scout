"""
Scan routes — kick off a scan, poll status, list, export PDF.

The actual scan execution lives in app.api.background.run_scan_task; this
router only wires HTTP I/O around it.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime

import uuid6
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.background import run_scan_task
from app.api.dependencies import get_default_org_id, parse_uuid
from app.auth.users import current_user
from app.db.session import get_db
from app.models import AWSConnection, Finding, Gap, Scan
from app.reports.scan_report import generate_scan_pdf
from app.schemas.scans import ScanCreateRequest, ScanResponse

logger = logging.getLogger(__name__)

# Every route here requires authentication. Data scoping (per-org) lands
# in Prompt 3 — for now, all authenticated users see the same default-org
# data.
router = APIRouter(
    prefix="/api/scans",
    tags=["scans"],
    dependencies=[Depends(current_user)],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _serialize_scan(scan: Scan) -> dict:
    """Build the GET /api/scans/{id} response dict for a complete scan."""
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


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.post("", response_model=ScanResponse)
async def start_scan(
    request: ScanCreateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    org_id: uuid.UUID = Depends(get_default_org_id),
):
    """Kick off a scan using a registered connection. Returns immediately;
    poll GET /api/scans/{scan_id} for results."""
    connection_uid = parse_uuid(request.connection_id)
    connection = await db.scalar(
        select(AWSConnection).where(
            AWSConnection.id == connection_uid, AWSConnection.not_deleted()
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")

    scan_id = uuid6.uuid7()
    scan = Scan(
        id=scan_id,
        org_id=org_id,
        connection_id=connection_uid,
        status="running",
        started_at=datetime.utcnow(),
        errors=[],
    )
    db.add(scan)
    await db.commit()

    background_tasks.add_task(run_scan_task, scan_id, connection_uid, request.sample_size)

    return ScanResponse(
        scan_id=str(scan_id),
        status="running",
        message="Scan started. Poll GET /api/scans/{scan_id} for results.",
    )


@router.get("/{scan_id}")
async def get_scan(scan_id: str, db: AsyncSession = Depends(get_db)):
    uid = parse_uuid(scan_id)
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


@router.get("/{scan_id}/pdf")
async def export_scan_pdf(scan_id: str, db: AsyncSession = Depends(get_db)):
    """Return a branded PDF compliance report for a completed scan."""
    uid = parse_uuid(scan_id)
    scan = await db.scalar(
        select(Scan)
        .options(
            selectinload(Scan.findings).selectinload(Finding.data_store),
            selectinload(Scan.gaps),
            selectinload(Scan.data_stores),
            selectinload(Scan.connection),
        )
        .where(Scan.id == uid, Scan.not_deleted())
    )
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    if scan.status != "complete":
        raise HTTPException(
            status_code=400,
            detail=f"PDF export is only available for completed scans (current status: {scan.status})",
        )

    scan_data = _serialize_scan(scan)
    scan_data["connection_name"] = scan.connection.name if scan.connection else None
    scan_data["connection_region"] = scan.connection.region if scan.connection else None

    try:
        pdf_bytes = await asyncio.to_thread(generate_scan_pdf, scan_data)
    except Exception as e:
        logger.error("pdf.generation_failed scan_id=%s error=%s", scan_id, e)
        raise HTTPException(status_code=500, detail="PDF generation failed — check server logs")

    date_str = scan.started_at.strftime("%Y-%m-%d")
    short_id = str(scan.id)[:8]
    filename = f"dpdp-scan-{short_id}-{date_str}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("")
async def list_scans(
    db: AsyncSession = Depends(get_db),
    org_id: uuid.UUID = Depends(get_default_org_id),
):
    findings_sq = (
        select(func.count(Finding.id))
        .where(Finding.scan_id == Scan.id)
        .correlate(Scan)
        .scalar_subquery()
    )
    gaps_sq = (
        select(func.count(Gap.id))
        .where(Gap.scan_id == Scan.id)
        .correlate(Scan)
        .scalar_subquery()
    )
    result = await db.execute(
        select(
            Scan,
            AWSConnection.name.label("conn_name"),
            AWSConnection.role_arn.label("conn_role_arn"),
            findings_sq.label("findings_count"),
            gaps_sq.label("gaps_count"),
        )
        .outerjoin(AWSConnection, Scan.connection_id == AWSConnection.id)
        .where(Scan.org_id == org_id, Scan.not_deleted())
        .order_by(Scan.started_at.desc())
    )
    return [
        {
            "scan_id": str(s.id),
            "status": s.status,
            "started_at": s.started_at.isoformat(),
            "connection_name": conn_name or (conn_role_arn.rsplit("/", 1)[-1] if conn_role_arn else None),
            "compliance_score": s.compliance_score,
            "compliance_grade": s.compliance_grade,
            "findings_count": findings_count,
            "gaps_count": gaps_count,
            "duration_seconds": (
                (s.completed_at - s.started_at).total_seconds()
                if s.completed_at else None
            ),
        }
        for s, conn_name, conn_role_arn, findings_count, gaps_count in result.all()
    ]
