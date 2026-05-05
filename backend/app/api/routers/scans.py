"""
Scan routes — kick off a scan, poll status, list, export PDF.

POST /api/scans enqueues an Arq job; the actual scan execution runs in
app.tasks.scan inside the Arq worker process. The previous FastAPI
BackgroundTasks setup left scans stuck on uvicorn restart; the worker
+ heartbeat + janitor combo (see app/tasks/) survives deploys.

RBAC matrix:
  POST /api/scans                  member+   (running scans is normal work)
  GET  /api/scans                  viewer+
  GET  /api/scans/{id}             viewer+
  GET  /api/scans/{id}/pdf         viewer+

Tenant scoping: every query filters by org_id derived from the active
membership; cross-org probing returns 404 (same as not-exist).
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Annotated

import uuid6
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import (
    current_membership,
    parse_uuid,
    require_role,
)
from app.audit.recorder import record_audit
from app.db.session import get_db
from app.models import AWSConnection, Finding, Gap, Scan, User
from app.models.audit_event import AuditCategory
from app.models.membership import Membership, MembershipRole
from app.reports.scan_report import generate_scan_pdf
from app.schemas.scans import ScanCreateRequest, ScanResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/scans", tags=["scans"])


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


async def _get_scan_for_org(
    scan_id: uuid.UUID,
    org_id: uuid.UUID,
    db: AsyncSession,
    *,
    eager_connection: bool = False,
) -> Scan:
    """Fetch a scan by id AND org_id together — same cross-org probe-prevention
    pattern as connections._get_connection_for_org."""
    options = [
        selectinload(Scan.findings).selectinload(Finding.data_store),
        selectinload(Scan.gaps),
        selectinload(Scan.data_stores),
    ]
    if eager_connection:
        options.append(selectinload(Scan.connection))

    scan = await db.scalar(
        select(Scan)
        .options(*options)
        .where(Scan.id == scan_id)
        .where(Scan.org_id == org_id)
        .where(Scan.not_deleted())
    )
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.post("", response_model=ScanResponse)
async def start_scan(
    payload: ScanCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.MEMBER))],
):
    """Kick off a scan using a registered connection. Creates the Scan row
    in 'running' state, enqueues an Arq job, returns immediately.
    Poll GET /api/scans/{scan_id} for status."""
    connection_uid = parse_uuid(payload.connection_id)

    # Verify the connection exists AND belongs to the current org. Same
    # 404-on-cross-org-probe pattern as connections.py.
    connection = await db.scalar(
        select(AWSConnection)
        .where(AWSConnection.id == connection_uid)
        .where(AWSConnection.org_id == membership.org_id)
        .where(AWSConnection.not_deleted())
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")

    scan_id = uuid6.uuid7()
    scan = Scan(
        id=scan_id,
        org_id=membership.org_id,
        connection_id=connection_uid,
        status="running",
        started_at=datetime.utcnow(),
        triggered_by="manual",
        triggered_by_user_id=membership.user_id,
        errors=[],
    )
    db.add(scan)
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SCAN,
        event_type="scan.triggered",
        resource_type="scan",
        resource_id=scan_id,
        metadata={
            "connection_id": str(connection_uid),
            "sample_size": payload.sample_size,
            "triggered_by": "manual",
        },
        request=request,
    )
    await db.commit()

    # Enqueue the scan in Arq. _job_id is an idempotency key — if the
    # same scan_id were enqueued twice (network retry, etc.), arq drops
    # the duplicate. The worker (app.tasks.worker) processes it.
    arq_pool = request.app.state.arq_pool
    await arq_pool.enqueue_job(
        "run_scan_job",
        scan_id,
        connection_uid,
        payload.sample_size,
        _job_id=f"scan:{scan_id}",
    )

    return ScanResponse(
        scan_id=str(scan_id),
        status="running",
        message="Scan started. Poll GET /api/scans/{scan_id} for results.",
    )


@router.get("/{scan_id}")
async def get_scan(
    scan_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    uid = parse_uuid(scan_id)
    scan = await _get_scan_for_org(uid, membership.org_id, db)

    # Resolve the actor email for manual scans so the UI can show
    # "Manual · alice@example.com" instead of just "Manual". Single
    # extra query, NULL for schedule/api/legacy rows.
    triggered_by_user_email: str | None = None
    if scan.triggered_by_user_id is not None:
        triggered_by_user_email = await db.scalar(
            select(User.email).where(User.id == scan.triggered_by_user_id)
        )

    base = {
        "triggered_by": scan.triggered_by,
        "triggered_by_user_email": triggered_by_user_email,
    }

    if scan.status == "running":
        return {"scan_id": scan_id, "status": "running", **base}
    if scan.status == "failed":
        return {
            "scan_id": scan_id,
            "status": "failed",
            "error_message": scan.error_message,
            "errors": scan.errors,
            **base,
        }
    return {**_serialize_scan(scan), **base}


@router.get("/{scan_id}/pdf")
async def export_scan_pdf(
    scan_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    """Return a branded PDF compliance report for a completed scan."""
    uid = parse_uuid(scan_id)
    scan = await _get_scan_for_org(uid, membership.org_id, db, eager_connection=True)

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
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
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
        .where(Scan.org_id == membership.org_id, Scan.not_deleted())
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
