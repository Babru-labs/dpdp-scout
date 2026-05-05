"""Scan schedule routes — one schedule per connection.

All routes nest under /api/connections/{connection_id}/schedule. Tenant
isolation: every handler resolves the parent connection via
`_get_connection_for_org`, so cross-org probing returns 404 just like
on the connections router.

RBAC matrix:
  GET    .../schedule          viewer+   (read everyone in org)
  POST   .../schedule          admin     (create / replace)
  PATCH  .../schedule          admin     (edit existing)
  DELETE .../schedule          admin     (soft-delete)
  POST   .../schedule/pause    admin     (paused = true convenience)
  POST   .../schedule/resume   admin     (paused = false convenience)

Soft-delete semantics: DELETE flips deleted_at. The partial unique
index on connection_id (where deleted_at IS NULL) means a new schedule
can be created on the same connection afterward without a conflict.
The old row stays for audit history.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import current_membership, parse_uuid, require_role
from app.api.routers.connections import _get_connection_for_org
from app.audit.recorder import record_audit
from app.db.session import get_db
from app.models import AWSConnection, ScanSchedule
from app.models.audit_event import AuditCategory
from app.models.membership import Membership, MembershipRole
from app.schemas.schedules import (
    ScheduleCreateRequest,
    ScheduleResponse,
    ScheduleUpdateRequest,
    _validate_cadence_fields,
)
from app.services.schedule_advance import compute_next_run

router = APIRouter(
    prefix="/api/connections/{connection_id}/schedule",
    tags=["schedules"],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _get_active_schedule(
    connection_id, db: AsyncSession
) -> ScanSchedule | None:
    """Return the live (non-deleted) schedule for a connection, or None."""
    return await db.scalar(
        select(ScanSchedule)
        .where(ScanSchedule.connection_id == connection_id)
        .where(ScanSchedule.not_deleted())
    )


async def _resolve_connection(
    connection_id_str: str,
    membership: Membership,
    db: AsyncSession,
) -> AWSConnection:
    uid = parse_uuid(connection_id_str)
    return await _get_connection_for_org(uid, membership.org_id, db)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("", response_model=ScheduleResponse)
async def get_schedule(
    connection_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    connection = await _resolve_connection(connection_id, membership, db)
    schedule = await _get_active_schedule(connection.id, db)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schedule


@router.post("", response_model=ScheduleResponse, status_code=201)
async def create_schedule(
    connection_id: str,
    payload: ScheduleCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Create a schedule. If one already exists for this connection it's
    soft-deleted first (replace semantics — keeps audit history)."""
    connection = await _resolve_connection(connection_id, membership, db)

    # An unverified connection has no role_arn; we'd never be able to scan
    # it, so refuse the schedule outright with a clear message rather than
    # silently failing every cron tick.
    if connection.role_arn is None:
        raise HTTPException(
            status_code=400,
            detail="Schedule cannot be created for an unverified connection.",
        )

    existing = await _get_active_schedule(connection.id, db)
    if existing is not None:
        existing.deleted_at = datetime.utcnow()
        await db.flush()

    now = datetime.utcnow()
    next_run_at = compute_next_run(
        cadence=payload.cadence,
        hour_utc=payload.hour_utc,
        day_of_week=payload.day_of_week,
        day_of_month=payload.day_of_month,
        reference=now,
    )

    schedule = ScanSchedule(
        org_id=membership.org_id,
        connection_id=connection.id,
        cadence=payload.cadence,
        hour_utc=payload.hour_utc,
        day_of_week=payload.day_of_week,
        day_of_month=payload.day_of_month,
        sample_size=payload.sample_size,
        paused=payload.paused,
        next_run_at=next_run_at,
    )
    db.add(schedule)
    await db.flush()
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SCHEDULE,
        event_type="schedule.created",
        resource_type="schedule",
        resource_id=schedule.id,
        metadata={
            "connection_id": str(connection.id),
            "cadence": str(payload.cadence),
            "hour_utc": payload.hour_utc,
            "replaced_existing": existing is not None,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(schedule)
    return schedule


@router.patch("", response_model=ScheduleResponse)
async def update_schedule(
    connection_id: str,
    payload: ScheduleUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Partial update. If cadence is included, re-validate the resulting
    (cadence, day_of_week, day_of_month) combo. If any timing field
    changed, recompute next_run_at from now."""
    connection = await _resolve_connection(connection_id, membership, db)
    schedule = await _get_active_schedule(connection.id, db)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")

    timing_changed = False

    if payload.cadence is not None:
        schedule.cadence = payload.cadence
        timing_changed = True
    if payload.hour_utc is not None:
        schedule.hour_utc = payload.hour_utc
        timing_changed = True
    if payload.day_of_week is not None:
        schedule.day_of_week = payload.day_of_week
        timing_changed = True
    if payload.day_of_month is not None:
        schedule.day_of_month = payload.day_of_month
        timing_changed = True
    if payload.sample_size is not None:
        schedule.sample_size = payload.sample_size
    if payload.paused is not None:
        schedule.paused = payload.paused

    # Re-validate the combined state — a PATCH might leave us with e.g.
    # cadence='weekly' but the existing day_of_month still set.
    try:
        _validate_cadence_fields(
            schedule.cadence,
            schedule.day_of_week,
            schedule.day_of_month,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    if timing_changed:
        schedule.next_run_at = compute_next_run(
            cadence=schedule.cadence,
            hour_utc=schedule.hour_utc,
            day_of_week=schedule.day_of_week,
            day_of_month=schedule.day_of_month,
            reference=datetime.utcnow(),
        )

    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SCHEDULE,
        event_type="schedule.updated",
        resource_type="schedule",
        resource_id=schedule.id,
        metadata={
            "connection_id": str(connection.id),
            "fields_changed": [
                k for k, v in payload.model_dump(exclude_none=True).items()
            ],
            "timing_recomputed": timing_changed,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(schedule)
    return schedule


@router.delete("", status_code=204)
async def delete_schedule(
    connection_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    connection = await _resolve_connection(connection_id, membership, db)
    schedule = await _get_active_schedule(connection.id, db)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    schedule.deleted_at = datetime.utcnow()
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SCHEDULE,
        event_type="schedule.deleted",
        resource_type="schedule",
        resource_id=schedule.id,
        metadata={"connection_id": str(connection.id)},
        request=request,
    )
    await db.commit()
    return None


@router.post("/pause", response_model=ScheduleResponse)
async def pause_schedule(
    connection_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    return await _set_paused(connection_id, paused=True, db=db, membership=membership, request=request)


@router.post("/resume", response_model=ScheduleResponse)
async def resume_schedule(
    connection_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    return await _set_paused(connection_id, paused=False, db=db, membership=membership, request=request)


async def _set_paused(
    connection_id: str,
    *,
    paused: bool,
    db: AsyncSession,
    membership: Membership,
    request: Request,
) -> ScanSchedule:
    connection = await _resolve_connection(connection_id, membership, db)
    schedule = await _get_active_schedule(connection.id, db)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    schedule.paused = paused
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SCHEDULE,
        event_type="schedule.paused" if paused else "schedule.resumed",
        resource_type="schedule",
        resource_id=schedule.id,
        metadata={"connection_id": str(connection.id)},
        request=request,
    )
    await db.commit()
    await db.refresh(schedule)
    return schedule
