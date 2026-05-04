"""User-scoped routes that don't fit fastapi-users' built-in users router.

Today: GET /api/users/me/memberships — used by the frontend workspace
switcher to populate its dropdown.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.users import current_user
from app.db.session import get_db
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.schemas.users import MembershipSummary

router = APIRouter(prefix="/api/users", tags=["users"])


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
