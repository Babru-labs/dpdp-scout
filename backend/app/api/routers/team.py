"""Team management — list members, change role, remove member.

RBAC matrix:
  GET    /api/team/members           viewer+
  PATCH  /api/team/members/{id}      admin
  DELETE /api/team/members/{id}      admin

Last-admin guard: the API will not allow demoting or removing the
final admin in an org. Callers must promote someone else first. This
runs after the role change is staged but before commit, so the count
reflects the post-mutation state.

Tenant isolation: every handler resolves the target via the current
org's memberships; cross-org access returns 404.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import current_membership, parse_uuid, require_role
from app.audit.recorder import record_audit
from app.db.session import get_db
from app.models import Membership, User
from app.models.audit_event import AuditCategory
from app.models.membership import MembershipRole

router = APIRouter(prefix="/api/team", tags=["team"])


# ---------------------------------------------------------------------------
# Schemas (inline — these are tiny)
# ---------------------------------------------------------------------------
class RoleUpdateRequest(BaseModel):
    role: MembershipRole


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _get_membership_for_org(
    target_user_id: UUID,
    org_id: UUID,
    db: AsyncSession,
) -> Membership:
    """Cross-org probe prevention — same 404 whether the target user
    isn't in this org or doesn't exist."""
    membership = await db.scalar(
        select(Membership)
        .where(Membership.user_id == target_user_id)
        .where(Membership.org_id == org_id)
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return membership


async def _admin_count(
    db: AsyncSession, org_id: UUID, *, exclude_user_id: UUID | None = None,
) -> int:
    """Count of admin memberships in the org. `exclude_user_id` lets
    callers ask 'how many admins WOULD remain if I removed/demoted X?'"""
    stmt = (
        select(func.count(Membership.id))
        .where(Membership.org_id == org_id)
        .where(Membership.role == MembershipRole.ADMIN.value)
    )
    if exclude_user_id is not None:
        stmt = stmt.where(Membership.user_id != exclude_user_id)
    result = await db.execute(stmt)
    return result.scalar_one()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("/members")
async def list_members(
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    """List members of the current org. Viewer+ can read."""
    # .unique() because User has lazy="joined" oauth_accounts (collection
    # eager-load); without it SQLAlchemy raises on .all().
    rows = (await db.execute(
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(Membership.org_id == membership.org_id)
        .order_by(Membership.created_at)
    )).unique()
    return [
        {
            "user_id": str(m.user_id),
            "email": u.email,
            "name": u.name,
            "role": m.role,
            "joined_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m, u in rows.all()
    ]


@router.patch("/members/{user_id}")
async def change_role(
    user_id: str,
    payload: RoleUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    target_uid = parse_uuid(user_id)
    target = await _get_membership_for_org(target_uid, membership.org_id, db)

    old_role = target.role
    new_role = payload.role.value

    if old_role == new_role:
        # No-op; idempotent. Return the current state without an audit
        # event (avoids audit-log noise on accidental double-clicks).
        return {
            "user_id": str(target.user_id),
            "role": target.role,
        }

    # Last-admin guard: if we're demoting an admin, count what would
    # remain.
    if old_role == MembershipRole.ADMIN.value and new_role != MembershipRole.ADMIN.value:
        remaining = await _admin_count(
            db, membership.org_id, exclude_user_id=target_uid,
        )
        if remaining == 0:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Cannot demote the last admin. Promote another "
                    "member to admin first."
                ),
            )

    target.role = new_role
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SETTINGS,
        event_type="team.role_changed",
        resource_type="user",
        resource_id=target.user_id,
        metadata={
            "target_user_id": str(target.user_id),
            "old_role": old_role,
            "new_role": new_role,
        },
        request=request,
    )
    await db.commit()
    return {
        "user_id": str(target.user_id),
        "role": target.role,
    }


@router.delete("/members/{user_id}", status_code=204)
async def remove_member(
    user_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Remove a member from the org. Admins can remove themselves only
    if at least one other admin remains."""
    target_uid = parse_uuid(user_id)
    target = await _get_membership_for_org(target_uid, membership.org_id, db)

    if target.role == MembershipRole.ADMIN.value:
        remaining = await _admin_count(
            db, membership.org_id, exclude_user_id=target_uid,
        )
        if remaining == 0:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Cannot remove the last admin. Promote another "
                    "member first, or transfer ownership."
                ),
            )

    target_role_at_removal = target.role
    await db.delete(target)
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.SETTINGS,
        event_type="team.member_removed",
        resource_type="user",
        resource_id=target_uid,
        metadata={
            "target_user_id": str(target_uid),
            "target_role": target_role_at_removal,
        },
        request=request,
    )
    await db.commit()
    return None
