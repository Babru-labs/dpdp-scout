"""Read-only audit log API.

GET /api/audit — paginated, filterable, scoped to current org.

Pagination uses `id` as cursor (uuid7 is time-ordered, so `id < cursor
ORDER BY id DESC` paginates without a separate sort key). Returned
`next_cursor` is the LAST event's id; client passes it on the next
call.

RBAC: viewer+ — every authenticated member of the org can read the
audit log. Admin-only on writes is irrelevant (the API is read-only;
events are written by record_audit at hook sites).
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import current_membership, parse_uuid
from app.db.session import get_db
from app.models import AuditEvent, User
from app.models.audit_event import AuditCategory
from app.models.membership import Membership

router = APIRouter(prefix="/api/audit", tags=["audit"])


_LIMIT_DEFAULT = 50
_LIMIT_MAX = 100


@router.get("")
async def list_audit_events(
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
    cursor: Optional[str] = Query(default=None, description="Last event id from prior page"),
    limit: int = Query(default=_LIMIT_DEFAULT, ge=1, le=_LIMIT_MAX),
    category: Optional[AuditCategory] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    actor_user_id: Optional[str] = Query(default=None),
    resource_type: Optional[str] = Query(default=None),
    resource_id: Optional[str] = Query(default=None),
    since: Optional[datetime] = Query(default=None),
    until: Optional[datetime] = Query(default=None),
):
    """Filtered, cursor-paginated audit feed for the active org."""
    # LEFT OUTER JOIN to users so we can return actor_email in one query.
    stmt = (
        select(AuditEvent, User.email)
        .outerjoin(User, AuditEvent.actor_user_id == User.id)
        .where(AuditEvent.org_id == membership.org_id)
        .order_by(desc(AuditEvent.id))
        .limit(limit + 1)  # +1 so we can detect "has next page"
    )

    if cursor is not None:
        try:
            cursor_uid = parse_uuid(cursor)
        except HTTPException:
            raise HTTPException(status_code=400, detail="Invalid cursor")
        stmt = stmt.where(AuditEvent.id < cursor_uid)
    if category is not None:
        stmt = stmt.where(AuditEvent.event_category == category.value)
    if event_type is not None:
        stmt = stmt.where(AuditEvent.event_type == event_type)
    if actor_user_id is not None:
        stmt = stmt.where(AuditEvent.actor_user_id == parse_uuid(actor_user_id))
    if resource_type is not None:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id is not None:
        stmt = stmt.where(AuditEvent.resource_id == parse_uuid(resource_id))
    if since is not None:
        stmt = stmt.where(AuditEvent.created_at >= since)
    if until is not None:
        stmt = stmt.where(AuditEvent.created_at <= until)

    result = await db.execute(stmt)
    rows = result.all()

    has_next = len(rows) > limit
    rows = rows[:limit]
    next_cursor = str(rows[-1][0].id) if has_next and rows else None

    return {
        "events": [
            {
                "id": str(event.id),
                "created_at": event.created_at.isoformat(),
                "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
                "actor_email": email,
                "actor_label": event.actor_label,
                "event_category": event.event_category,
                "event_type": event.event_type,
                "resource_type": event.resource_type,
                "resource_id": str(event.resource_id) if event.resource_id else None,
                "metadata": event.metadata_ or {},
                "ip_address": event.ip_address,
            }
            for event, email in rows
        ],
        "next_cursor": next_cursor,
    }
