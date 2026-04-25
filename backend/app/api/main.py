"""
FastAPI app — DPDP Scout scan endpoints.

Endpoints:
  POST /api/connections              — register a customer's cross-account IAM role
  GET  /api/connections              — list connections for the default org
  GET  /api/connections/{id}/verify  — test AssumeRole + GetCallerIdentity
  GET  /api/connections/{id}/cloudformation — serve the CFN deployment template
  POST /api/scans                    — kick off a scan (connection_id required)
  GET  /api/scans/{id}               — get scan status + results
  GET  /api/scans                    — list all scans (dashboard)
  GET  /api/health
"""
import asyncio
import logging
import os
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import quote

from dotenv import load_dotenv

load_dotenv(override=True)

import uuid6
from botocore.exceptions import ClientError
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.compliance.orchestrator import ScanOrchestrator, ScanReport
from app.reports.scan_report import generate_scan_pdf
from app.db.session import async_session_factory, get_db, get_session
from app.models import AWSConnection, Gap, Organization, Scan, ScannedDataStore, Finding
from app.scanners.aws_scanner import AWSScanner, verify_role_assumption

logger = logging.getLogger(__name__)
# Uvicorn's LOGGING_CONFIG leaves the root logger without handlers, so
# application loggers at INFO level go nowhere. Attach one directly.
_log_handler = logging.StreamHandler()
_log_handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
logger.addHandler(_log_handler)
logger.setLevel(logging.INFO)

# ---------------------------------------------------------------------------
# CloudFormation template
#
# Placeholders substituted at serve time:
#   DPDP_SCOUT_ACCOUNT_ID  — our AWS account ID (env: DPDP_SCOUT_AWS_ACCOUNT_ID)
#   DPDP_SCOUT_EXTERNAL_ID — connection's external_id (as the Parameter Default)
#
# Launch Stack flow: S3-hosted copy of this template (no Default) + ExternalId
# passed via ?param_ExternalId= in the console URL. Requires env var
# DPDP_SCOUT_CFN_TEMPLATE_S3_URL pointing to the public S3 object.
# ---------------------------------------------------------------------------
_CFN_TEMPLATE = """\
AWSTemplateFormatVersion: "2010-09-09"
Description: >
  DPDP Scout scanner role. Creates a read-only cross-account IAM role that
  allows DPDP Scout to discover and classify personal data in your S3 buckets,
  RDS instances, and DynamoDB tables for DPDP Act 2023 compliance reporting.
  All permissions are read-only; no data is modified or deleted.

Parameters:
  ExternalId:
    Type: String
    Default: "DPDP_SCOUT_EXTERNAL_ID"
    MinLength: 32
    Description: >
      Unique external ID for confused-deputy protection. Pre-filled by DPDP
      Scout -- do not change this value.

Resources:
  DPDPScoutScannerRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: DPDPScoutScanner
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal:
              AWS: "arn:aws:iam::DPDP_SCOUT_ACCOUNT_ID:root"
            Action: sts:AssumeRole
            Condition:
              StringEquals:
                sts:ExternalId: !Ref ExternalId
      Tags:
        - Key: ManagedBy
          Value: DPDPScout
        - Key: CreatedBy
          Value: CloudFormation
      Policies:
        - PolicyName: DPDPScoutReadOnly
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Sid: S3Discovery
                Effect: Allow
                Action:
                  - s3:ListAllMyBuckets
                  - s3:GetBucketLocation
                  - s3:GetEncryptionConfiguration
                  - s3:GetBucketPublicAccessBlock
                  - s3:ListBucket
                  - s3:GetObject
                Resource: "*"
              - Sid: RDSDiscovery
                Effect: Allow
                Action:
                  - rds:DescribeDBInstances
                Resource: "*"
              - Sid: DynamoDBDiscovery
                Effect: Allow
                Action:
                  - dynamodb:ListTables
                  - dynamodb:DescribeTable
                  - dynamodb:Scan
                Resource: "*"
              - Sid: STSVerify
                Effect: Allow
                Action:
                  - sts:GetCallerIdentity
                Resource: "*"

Outputs:
  RoleArn:
    Description: >
      Paste this Role ARN into DPDP Scout to complete setup, then click Verify.
    Value: !GetAtt DPDPScoutScannerRole.Arn
"""

_ROLE_ARN_RE = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@/-]+$")


def _launch_stack_url(connection: "AWSConnection") -> str | None:
    """Build the AWS Console 'Launch Stack' URL for one-click CFN deployment.

    Requires DPDP_SCOUT_CFN_TEMPLATE_S3_URL to point to the S3-hosted generic
    template (ExternalId as a required Parameter, no Default). Returns None when
    the env var is absent so callers can surface a clear 'not yet configured' signal.
    """
    s3_url = os.getenv("DPDP_SCOUT_CFN_TEMPLATE_S3_URL")
    if not s3_url:
        return None
    return (
        "https://console.aws.amazon.com/cloudformation/home"
        f"?region={connection.region}"
        "#/stacks/create/review"
        f"?stackName=dpdp-scout-connection"
        f"&templateURL={quote(s3_url, safe='')}"
        f"&param_ExternalId={connection.external_id}"
    )


# ---------------------------------------------------------------------------
# Lifespan — validate required env vars and create default org once at startup
# ---------------------------------------------------------------------------
def _require_env(name: str) -> str:
    """Return the value of a required environment variable or raise clearly."""
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set. "
            f"Add it to your .env file and restart. "
            f"See .env.example for details."
        )
    return value


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.aws_account_id = _require_env("DPDP_SCOUT_AWS_ACCOUNT_ID")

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
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------
class CreateConnectionRequest(BaseModel):
    region: str = Field("ap-south-1", description="AWS region to scan")
    name: str | None = Field(None, description="Human-readable label for this connection")


class VerifyConnectionRequest(BaseModel):
    role_arn: str

    @field_validator("role_arn")
    @classmethod
    def validate_role_arn(cls, v: str) -> str:
        if not _ROLE_ARN_RE.match(v):
            raise ValueError(
                "role_arn must match arn:aws:iam::<12-digits>:role/<name>"
            )
        return v


class StartScanRequest(BaseModel):
    connection_id: str = Field(..., description="ID of a registered AWSConnection")
    sample_size: int = Field(100, ge=10, le=1000)


class ScanResponse(BaseModel):
    scan_id: str
    status: str
    message: str


# ---------------------------------------------------------------------------
# Endpoints — connections
# ---------------------------------------------------------------------------
@app.post("/api/connections", status_code=201)
async def create_connection(
    request: CreateConnectionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a cross-account IAM role. Returns the external_id and a
    CloudFormation template URL the customer deploys in their AWS account."""
    connection = AWSConnection(
        org_id=app.state.default_org_id,
        name=request.name,
        external_id=secrets.token_urlsafe(32),
        region=request.region,
    )
    db.add(connection)
    await db.commit()
    await db.refresh(connection)
    return {
        "connection_id": str(connection.id),
        "name": connection.name,
        "external_id": connection.external_id,
        "region": connection.region,
        "cloudformation_url": f"/api/connections/{connection.id}/cloudformation",
        "launch_stack_url": _launch_stack_url(connection),
    }


@app.get("/api/connections")
async def list_connections(db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(AWSConnection)
        .where(
            AWSConnection.org_id == app.state.default_org_id,
            AWSConnection.not_deleted(),
        )
        .order_by(AWSConnection.created_at.desc())
    )
    return [
        {
            "connection_id": str(c.id),
            "name": c.name,
            "external_id": c.external_id,
            "region": c.region,
            "status": _connection_status(c),
            "verified_at": c.verified_at.isoformat() if c.verified_at else None,
            "last_scanned_at": c.last_scanned_at.isoformat() if c.last_scanned_at else None,
            "launch_stack_url": _launch_stack_url(c),
        }
        for c in rows
    ]


@app.get("/api/connections/{connection_id}")
async def get_connection(connection_id: str, db: AsyncSession = Depends(get_db)):
    """Return a single connection with its scan history (cap 50, most recent first)."""
    uid = _parse_uuid(connection_id)
    connection = await db.scalar(
        select(AWSConnection).where(
            AWSConnection.id == uid, AWSConnection.not_deleted()
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")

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
        select(Scan, findings_sq.label("findings_count"), gaps_sq.label("gaps_count"))
        .where(Scan.connection_id == uid, Scan.not_deleted())
        .order_by(Scan.started_at.desc())
        .limit(50)
    )
    scans = [
        {
            "scan_id": str(s.id),
            "status": s.status,
            "started_at": s.started_at.isoformat(),
            "compliance_score": s.compliance_score,
            "compliance_grade": s.compliance_grade,
            "findings_count": fc,
            "gaps_count": gc,
            "duration_seconds": (
                (s.completed_at - s.started_at).total_seconds()
                if s.completed_at else None
            ),
        }
        for s, fc, gc in result.all()
    ]
    return {
        "connection_id": str(connection.id),
        "name": connection.name,
        "external_id": connection.external_id,
        "region": connection.region,
        "role_arn": connection.role_arn,
        "status": _connection_status(connection),
        "verified_at": connection.verified_at.isoformat() if connection.verified_at else None,
        "last_scanned_at": connection.last_scanned_at.isoformat() if connection.last_scanned_at else None,
        "created_at": connection.created_at.isoformat() if connection.created_at else None,
        "launch_stack_url": _launch_stack_url(connection),
        "scans": scans,
    }


def _connection_status(c: "AWSConnection") -> str:
    if c.role_arn is None:
        return "pending"
    if c.verified_at is not None:
        return "verified"
    return "failed"


@app.post("/api/connections/{connection_id}/verify")
async def verify_connection(
    connection_id: str,
    request: VerifyConnectionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Store the IAM role ARN and verify it with AssumeRole + GetCallerIdentity."""
    uid = _parse_uuid(connection_id)
    connection = await db.scalar(
        select(AWSConnection).where(
            AWSConnection.id == uid, AWSConnection.not_deleted()
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")

    connection.role_arn = request.role_arn
    try:
        result = verify_role_assumption(request.role_arn, connection.external_id)
        connection.verified_at = datetime.utcnow()
        await db.commit()
        return result
    except ClientError as e:
        await db.commit()  # persist role_arn so status becomes "failed"
        raise HTTPException(
            status_code=400,
            detail=f"Role assumption failed: {e.response['Error']['Message']}",
        )


@app.delete("/api/connections/{connection_id}", status_code=204)
async def delete_connection(
    connection_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete a connection. Scan history is preserved."""
    uid = _parse_uuid(connection_id)
    connection = await db.scalar(
        select(AWSConnection).where(
            AWSConnection.id == uid, AWSConnection.not_deleted()
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")
    connection.deleted_at = datetime.utcnow()
    await db.commit()
    return Response(status_code=204)


@app.get("/api/connections/{connection_id}/cloudformation")
async def get_cloudformation_template(
    connection_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Return a ready-to-deploy CloudFormation YAML with external_id pre-filled."""
    uid = _parse_uuid(connection_id)
    connection = await db.scalar(
        select(AWSConnection).where(
            AWSConnection.id == uid, AWSConnection.not_deleted()
        )
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")

    template = _CFN_TEMPLATE.replace("DPDP_SCOUT_ACCOUNT_ID", app.state.aws_account_id)
    template = template.replace("DPDP_SCOUT_EXTERNAL_ID", connection.external_id)
    filename = f"dpdp-scout-connection-{connection.id}.yaml"
    return Response(
        content=template,
        media_type="application/x-yaml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Endpoints — scans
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
    """Kick off a scan using a registered connection. Returns immediately;
    poll GET /api/scans/{scan_id} for results."""
    connection_uid = _parse_uuid(request.connection_id)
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
        org_id=app.state.default_org_id,
        connection_id=connection_uid,
        status="running",
        started_at=datetime.utcnow(),
        errors=[],
    )
    db.add(scan)
    await db.commit()

    background_tasks.add_task(_run_scan_task, scan_id, connection_uid, request.sample_size)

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


@app.get("/api/scans/{scan_id}/pdf")
async def export_scan_pdf(scan_id: str, db: AsyncSession = Depends(get_db)):
    """Return a branded PDF compliance report for a completed scan."""
    uid = _parse_uuid(scan_id)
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


@app.get("/api/scans")
async def list_scans(db: AsyncSession = Depends(get_db)):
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
        .where(Scan.org_id == app.state.default_org_id, Scan.not_deleted())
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


# ---------------------------------------------------------------------------
# Background task
# ---------------------------------------------------------------------------
async def _run_scan_task(scan_id: uuid.UUID, connection_id: uuid.UUID, sample_size: int):
    t0 = time.monotonic()
    logger.info("scan.start scan_id=%s connection_id=%s sample_size=%d", scan_id, connection_id, sample_size)
    async with get_session() as session:
        try:
            connection = await session.get(AWSConnection, connection_id)
            if not connection:
                raise ValueError(f"Connection {connection_id} not found")
            logger.info("scan.connection_loaded scan_id=%s role_arn=%s region=%s", scan_id, connection.role_arn, connection.region)

            scanner = AWSScanner.from_connection(
                role_arn=connection.role_arn,
                external_id=connection.external_id,
                region=connection.region,
            )
            orchestrator = ScanOrchestrator(sample_size=sample_size)

            logger.info("scan.orchestrator_start scan_id=%s", scan_id)
            t_scan = time.monotonic()
            report = await asyncio.to_thread(orchestrator.run_scan, scanner, str(scan_id))
            logger.info(
                "scan.orchestrator_done scan_id=%s elapsed=%.1fs stores=%d findings=%d gaps=%d score=%s",
                scan_id, time.monotonic() - t_scan,
                report.data_stores_scanned, len(report.findings), len(report.gaps),
                report.compliance_score.score if report.compliance_score else None,
            )

            logger.info("scan.persist_start scan_id=%s", scan_id)
            await _persist_report(session, scan_id, report)

            connection.last_scanned_at = datetime.utcnow()
            await session.commit()
            logger.info("scan.complete scan_id=%s total_elapsed=%.1fs", scan_id, time.monotonic() - t0)
        except Exception:
            import traceback
            traceback.print_exc()
            logger.error("scan.failed scan_id=%s elapsed=%.1fs", scan_id, time.monotonic() - t0)
            scan = await session.get(Scan, scan_id)
            if scan:
                scan.status = "failed"
                await session.commit()


async def _persist_report(session: AsyncSession, scan_id: uuid.UUID, report: ScanReport):
    scan = await session.get(Scan, scan_id)
    if not scan:
        return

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

    await session.flush()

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
# Helpers
# ---------------------------------------------------------------------------
def _parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID format")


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
