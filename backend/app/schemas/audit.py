"""Pydantic schemas for /api/audit responses.

`actor_email` is populated via LEFT JOIN to users when actor_user_id
is set; NULL for system events (worker / scheduler / janitor) and for
events whose actor was hard-deleted (FK ON DELETE SET NULL).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.audit_event import AuditCategory


class AuditEventResponse(BaseModel):
    id: UUID
    created_at: datetime
    actor_user_id: Optional[UUID]
    actor_email: Optional[str]
    actor_label: Optional[str]
    event_category: AuditCategory
    event_type: str
    resource_type: Optional[str]
    resource_id: Optional[UUID]
    metadata: dict[str, Any]
    ip_address: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class AuditEventListResponse(BaseModel):
    events: list[AuditEventResponse]
    next_cursor: Optional[UUID]
