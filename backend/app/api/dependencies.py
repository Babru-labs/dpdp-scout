"""
Shared FastAPI dependency helpers.

Authentication: `current_user` (re-exported from app.auth.users) gates
on a valid session cookie. Multi-tenancy: `current_membership` resolves
the active org for the request (X-Org-Id header or first membership);
`current_org` is a convenience that returns the Organization itself.
RBAC: `require_role(min_role)` is a factory that produces a dependency
which 403s when the membership's role doesn't meet the threshold.

The X-Org-Id header is a custom convention (not standard). The frontend
sends it whenever the user has more than one active membership; absent
the header, the first membership wins (deterministic via created_at).
"""
from __future__ import annotations

import uuid
from typing import Annotated, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.users import current_user
from app.db.session import get_db
from app.models.membership import Membership, MembershipRole
from app.models.organization import Organization
from app.models.user import User


__all__ = [
    "current_user",
    "current_membership",
    "current_org",
    "require_role",
    "get_aws_account_id",
    "parse_uuid",
]


# ---------------------------------------------------------------------------
# Org / membership resolution
# ---------------------------------------------------------------------------
async def current_membership(
    user: Annotated[User, Depends(current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_org_id: Annotated[Optional[uuid.UUID], Header(alias="X-Org-Id")] = None,
) -> Membership:
    """Resolves the active Membership for the authenticated user.

    If X-Org-Id header is provided, returns the membership linking this
    user to that org; 404 if the user isn't a member of that org.

    Without X-Org-Id, returns the user's earliest-created membership
    (deterministic). 403 if the user has no active memberships at all.
    """
    stmt = (
        select(Membership)
        .join(Organization, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .where(Organization.deleted_at.is_(None))
        .order_by(Membership.created_at)
    )
    result = await db.execute(stmt)
    memberships = list(result.scalars().all())

    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active membership for this user.",
        )

    if x_org_id is None:
        return memberships[0]

    for m in memberships:
        if m.org_id == x_org_id:
            return m

    # User isn't a member of the requested org. Return the same 404 as
    # "org doesn't exist" so we don't leak existence to outsiders.
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="You are not a member of the requested organization.",
    )


async def current_org(
    membership: Annotated[Membership, Depends(current_membership)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Organization:
    """Convenience: returns the Organization the current request is scoped to."""
    org = await db.scalar(
        select(Organization).where(Organization.id == membership.org_id)
    )
    if org is None:
        # FK guarantees this never happens in normal flow; defensive guard.
        raise HTTPException(
            status_code=500, detail="Membership references missing org."
        )
    return org


# ---------------------------------------------------------------------------
# Role-based access control
# ---------------------------------------------------------------------------
ROLE_RANK = {
    MembershipRole.VIEWER.value: 0,
    MembershipRole.MEMBER.value: 1,
    MembershipRole.ADMIN.value: 2,
}


def require_role(min_role: MembershipRole):
    """Factory: returns a dependency that 403s when membership.role
    doesn't meet min_role.

    Use as `Depends(require_role(MembershipRole.ADMIN))`. The returned
    dependency yields the Membership, so a route can do:

        m: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))]

    and use `m.org_id` directly without a second `current_membership`
    lookup.
    """
    min_rank = ROLE_RANK[min_role.value]

    async def _check(
        membership: Annotated[Membership, Depends(current_membership)],
    ) -> Membership:
        if ROLE_RANK.get(membership.role, -1) < min_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires {min_role.value} role.",
            )
        return membership

    return _check


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------
async def get_aws_account_id(request: Request) -> str:
    """Returns DPDP Scout's AWS account ID, set by the lifespan handler."""
    return request.app.state.aws_account_id


def parse_uuid(value: str) -> uuid.UUID:
    """Parse a path-parameter string as a UUID; raise 400 on failure."""
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID format")
