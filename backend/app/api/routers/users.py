"""User-scoped routes that don't fit fastapi-users' built-in users router.

Today:
- GET /api/users/me/memberships — used by the frontend workspace
  switcher to populate its dropdown.
- POST /api/users/me/resource-access-check — used by the smart-404
  flow to find which (if any) of the user's orgs holds a given
  resource that 404'd in the active org.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.users import current_user
from app.db.session import get_db
from app.models.aws_connection import AWSConnection
from app.models.invite import Invite
from app.models.membership import Membership
from app.models.notification_channel import NotificationChannel
from app.models.organization import Organization
from app.models.scan import Scan
from app.models.scan_schedule import ScanSchedule
from app.models.user import User
from app.schemas.users import (
    MembershipSummary,
    ResourceAccessCheckRequest,
    ResourceAccessCheckResponse,
)

router = APIRouter(prefix="/api/users", tags=["users"])


# Maps the wire-level resource_type to (Model, has_soft_delete). Keep
# in sync with schemas.users.ResourceType. Adding a new entry requires
# the model to have an `id` PK and an `org_id` FK column.
_RESOURCE_MODEL_MAP: dict[str, tuple[type, bool]] = {
    "connection": (AWSConnection, True),
    "scan":       (Scan,           True),
    "schedule":   (ScanSchedule,   True),
    "channel":    (NotificationChannel, True),
    "invite":     (Invite,         False),  # invites have no soft-delete
}


@router.get("/me/memberships", response_model=list[MembershipSummary])
async def list_my_memberships(
    user: Annotated[User, Depends(current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[MembershipSummary]:
    """All non-deleted orgs the current user has a membership in.

    Ordered by membership.created_at ascending — same ordering rule as
    `current_membership` uses to pick the default (no-X-Org-Id) org.
    """
    stmt = (
        select(Membership)
        .options(selectinload(Membership.organization))
        .join(Organization, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .where(Organization.deleted_at.is_(None))
        .order_by(Membership.created_at)
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()
    return [
        MembershipSummary(
            org_id=m.org_id,
            org_name=m.organization.name,
            role=m.role,
        )
        for m in rows
    ]


@router.post("/me/resource-access-check", response_model=ResourceAccessCheckResponse)
async def check_resource_access(
    payload: ResourceAccessCheckRequest,
    user: Annotated[User, Depends(current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ResourceAccessCheckResponse:
    """Check whether the current user has access to a specific resource
    in any of their orgs (not just the currently-active one).

    Used by the smart-404 flow: when a resource lookup 404s in the
    active workspace, the frontend calls this to see if the resource
    exists in another workspace the user is a member of, and offers a
    one-click switch instead of a generic not-found page.

    Privacy: this endpoint is information disclosure scoped to
    "resources I have a membership relationship with." A user can't
    probe arbitrary resource ids — only ids in orgs they're already
    members of. So this surfaces nothing they couldn't already learn
    by switching workspaces and looking themselves.
    """
    # All non-deleted orgs the user is a member of, ordered by
    # membership.created_at so the first match is the user's "primary"
    # org if a resource id happens to exist in two of their orgs (rare
    # but theoretically possible since UUIDs are global, not per-org).
    memberships = (
        await db.execute(
            select(Membership)
            .options(selectinload(Membership.organization))
            .join(Organization, Membership.org_id == Organization.id)
            .where(Membership.user_id == user.id)
            .where(Organization.deleted_at.is_(None))
            .order_by(Membership.created_at)
        )
    ).scalars().all()

    if not memberships:
        return ResourceAccessCheckResponse(accessible=False)

    Model, has_soft_delete = _RESOURCE_MODEL_MAP[payload.resource_type]
    org_ids = [m.org_id for m in memberships]

    # Single SELECT: "does this id exist in any of my org_ids?"
    stmt = select(Model.org_id).where(
        Model.id == payload.resource_id,
        Model.org_id.in_(org_ids),
    )
    if has_soft_delete:
        stmt = stmt.where(Model.deleted_at.is_(None))

    found_org_id = (await db.execute(stmt)).scalar_one_or_none()
    if found_org_id is None:
        return ResourceAccessCheckResponse(accessible=False)

    membership = next(m for m in memberships if m.org_id == found_org_id)
    return ResourceAccessCheckResponse(
        accessible=True,
        org_id=membership.org_id,
        org_name=membership.organization.name,
        role=membership.role,
    )
