"""
Connection routes — register, verify, list, get, delete + serve the
CloudFormation template that customers deploy in their AWS account.

Every route is org-scoped: the active org comes from
`current_membership` (X-Org-Id header or first membership). Cross-org
probing returns 404 (same status as "doesn't exist") so existence isn't
leaked.

RBAC matrix:
  POST /api/connections                    admin   (grants AWS access)
  GET  /api/connections                    viewer+
  GET  /api/connections/{id}               viewer+
  POST /api/connections/{id}/verify        admin
  DELETE /api/connections/{id}             admin
  GET  /api/connections/{id}/cloudformation viewer+
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    current_membership,
    get_aws_account_id,
    parse_uuid,
    require_role,
)
from app.audit.recorder import record_audit
from app.config import settings
from app.db.session import get_db
from app.models import AWSConnection, Finding, Gap, Scan, ScanSchedule
from app.models.audit_event import AuditCategory
from app.models.membership import Membership, MembershipRole
from app.schemas.connections import (
    ConnectionCreateRequest,
    ConnectionVerifyRequest,
)
from app.scanners.aws_scanner import verify_role_assumption

router = APIRouter(prefix="/api/connections", tags=["connections"])


# ---------------------------------------------------------------------------
# CloudFormation template
#
# Placeholders substituted at serve time:
#   DPDP_SCOUT_ACCOUNT_ID  — our AWS account ID (settings.dpdp_scout_aws_account_id)
#   DPDP_SCOUT_EXTERNAL_ID — connection's external_id (as the Parameter Default)
#
# Launch Stack flow: S3-hosted copy of this template (no Default) + ExternalId
# passed via ?param_ExternalId= in the console URL. Requires
# settings.dpdp_scout_cfn_template_s3_url to point to the public S3 object.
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
      # Stack-suffixed so customers can deploy multiple stacks per AWS
      # account (separate workspaces, business units) and can delete-then-
      # redeploy without "DPDPScoutScanner already exists" collisions.
      RoleName: !Sub "DPDPScoutScanner-${AWS::StackName}"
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


def _launch_stack_url(connection: AWSConnection) -> str | None:
    """Build the AWS Console 'Launch Stack' URL for one-click CFN deployment."""
    s3_url = settings.dpdp_scout_cfn_template_s3_url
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


def _connection_status(c: AWSConnection) -> str:
    if c.role_arn is None:
        return "pending"
    if c.verified_at is not None:
        return "verified"
    return "failed"


def _serialize_schedule(s: ScanSchedule) -> dict:
    """Match ScheduleResponse shape so the frontend uses one type."""
    return {
        "id": str(s.id),
        "connection_id": str(s.connection_id),
        "cadence": s.cadence,
        "hour_utc": s.hour_utc,
        "day_of_week": s.day_of_week,
        "day_of_month": s.day_of_month,
        "sample_size": s.sample_size,
        "paused": s.paused,
        "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
        "next_run_at": s.next_run_at.isoformat(),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


async def _get_connection_for_org(
    connection_id: uuid.UUID,
    org_id: uuid.UUID,
    db: AsyncSession,
) -> AWSConnection:
    """Fetch a connection by id AND org_id together. Filtering by org_id
    prevents cross-org probing — a user gets the same 404 whether the
    connection doesn't exist or simply belongs to another org."""
    result = await db.scalar(
        select(AWSConnection)
        .where(AWSConnection.id == connection_id)
        .where(AWSConnection.org_id == org_id)
        .where(AWSConnection.not_deleted())
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    return result


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.post("", status_code=201)
async def create_connection(
    payload: ConnectionCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Register a cross-account IAM role. Returns the external_id and a
    CloudFormation template URL the customer deploys in their AWS account."""
    connection = AWSConnection(
        org_id=membership.org_id,
        name=payload.name,
        external_id=secrets.token_urlsafe(32),
        region=payload.region,
    )
    db.add(connection)
    await db.flush()  # populate connection.id for the audit row
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CONNECTION,
        event_type="connection.created",
        resource_type="connection",
        resource_id=connection.id,
        metadata={"name": connection.name, "region": connection.region},
        request=request,
    )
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


@router.get("")
async def list_connections(
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    """List connections for the current org. Viewer+ — every authenticated
    user with an active membership in the org can read.

    Includes a compact `schedule_summary` (cadence + paused flag) so the
    list view can show a "🕐 Daily" / "🕐 Paused" indicator without an
    extra round-trip per connection.
    """
    # LEFT OUTER JOIN to ScanSchedule so connections without a schedule
    # still appear. Filter on ScanSchedule.deleted_at IS NULL inside the
    # join condition (NOT in WHERE) so the join doesn't drop unscheduled
    # connections.
    #
    # NOTE: This LEFT JOIN assumes one schedule per connection (enforced
    # by the partial unique index uq_scan_schedules_connection). If
    # multi-schedule per connection lands in the future, this join will
    # Cartesian-product the response. Refactor to a subquery with
    # array_agg or a JSON aggregate at that point.
    result = await db.execute(
        select(AWSConnection, ScanSchedule)
        .outerjoin(
            ScanSchedule,
            (ScanSchedule.connection_id == AWSConnection.id)
            & ScanSchedule.deleted_at.is_(None),
        )
        .where(AWSConnection.org_id == membership.org_id)
        .where(AWSConnection.not_deleted())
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
            "schedule_summary": (
                {"cadence": s.cadence, "paused": s.paused} if s else None
            ),
        }
        for c, s in result.all()
    ]


@router.get("/{connection_id}")
async def get_connection(
    connection_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    """Return a single connection with its scan history (cap 50, most recent first)."""
    uid = parse_uuid(connection_id)
    connection = await _get_connection_for_org(uid, membership.org_id, db)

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
    # Pull the live (non-deleted) schedule, if any. Separate query rather
    # than the relationship to keep the JSON-shape build self-contained.
    schedule = await db.scalar(
        select(ScanSchedule)
        .where(ScanSchedule.connection_id == uid)
        .where(ScanSchedule.not_deleted())
    )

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
        "schedule": _serialize_schedule(schedule) if schedule else None,
    }


@router.post("/{connection_id}/verify")
async def verify_connection(
    connection_id: str,
    payload: ConnectionVerifyRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Store the IAM role ARN and verify it with AssumeRole + GetCallerIdentity."""
    uid = parse_uuid(connection_id)
    connection = await _get_connection_for_org(uid, membership.org_id, db)

    connection.role_arn = payload.role_arn
    try:
        result = verify_role_assumption(payload.role_arn, connection.external_id)
        connection.verified_at = datetime.utcnow()
        await record_audit(
            session=db,
            org_id=membership.org_id,
            actor_user_id=membership.user_id,
            event_category=AuditCategory.CONNECTION,
            event_type="connection.verified",
            resource_type="connection",
            resource_id=connection.id,
            metadata={"role_arn": payload.role_arn, "success": True},
            request=request,
        )
        await db.commit()
        return result
    except ClientError as e:
        await record_audit(
            session=db,
            org_id=membership.org_id,
            actor_user_id=membership.user_id,
            event_category=AuditCategory.CONNECTION,
            event_type="connection.verified",
            resource_type="connection",
            resource_id=connection.id,
            metadata={
                "role_arn": payload.role_arn,
                "success": False,
                "error": e.response.get("Error", {}).get("Message"),
            },
            request=request,
        )
        await db.commit()  # persist role_arn so status becomes "failed"
        raise HTTPException(
            status_code=400,
            detail=f"Role assumption failed: {e.response['Error']['Message']}",
        )


@router.delete("/{connection_id}", status_code=204)
async def delete_connection(
    connection_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Soft-delete a connection. Scan history is preserved."""
    uid = parse_uuid(connection_id)
    connection = await _get_connection_for_org(uid, membership.org_id, db)
    connection.deleted_at = datetime.utcnow()
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CONNECTION,
        event_type="connection.deleted",
        resource_type="connection",
        resource_id=connection.id,
        metadata={"name": connection.name},
        request=request,
    )
    await db.commit()
    return Response(status_code=204)


@router.get("/{connection_id}/cloudformation")
async def get_cloudformation_template(
    connection_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
    aws_account_id: Annotated[str, Depends(get_aws_account_id)],
):
    """Return a ready-to-deploy CloudFormation YAML with external_id pre-filled."""
    uid = parse_uuid(connection_id)
    connection = await _get_connection_for_org(uid, membership.org_id, db)

    template = _CFN_TEMPLATE.replace("DPDP_SCOUT_ACCOUNT_ID", aws_account_id)
    template = template.replace("DPDP_SCOUT_EXTERNAL_ID", connection.external_id)
    filename = f"dpdp-scout-connection-{connection.id}.yaml"
    return Response(
        content=template,
        media_type="application/x-yaml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
