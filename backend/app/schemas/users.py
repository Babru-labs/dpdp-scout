"""User + membership schemas.

UserRead/UserCreate/UserUpdate extend fastapi-users base schemas with
our `name` field. MembershipSummary is the row shape returned by
GET /api/users/me/memberships (for the frontend workspace switcher).
"""
from __future__ import annotations

import uuid
from typing import Literal, Optional

from fastapi_users import schemas
from pydantic import BaseModel


class UserRead(schemas.BaseUser[uuid.UUID]):
    name: Optional[str] = None


class UserCreate(schemas.BaseUserCreate):
    name: Optional[str] = None


class UserUpdate(schemas.BaseUserUpdate):
    name: Optional[str] = None


class MembershipSummary(BaseModel):
    """One row in GET /api/users/me/memberships."""
    org_id: uuid.UUID
    org_name: str
    role: str  # MembershipRole values: "admin" | "member" | "viewer"


# Resource types the smart-404 flow can probe. Keep this list narrow —
# the endpoint is information disclosure scoped to "things the user is
# already a member of," and adding new resource types here means
# adding rows to ResourceAccessChecker._MODEL_MAP.
ResourceType = Literal["connection", "scan", "schedule", "channel", "invite"]


class ResourceAccessCheckRequest(BaseModel):
    """POST body for /api/users/me/resource-access-check."""
    resource_type: ResourceType
    resource_id: uuid.UUID


class ResourceAccessCheckResponse(BaseModel):
    """Reply shape. accessible=True ⇒ the user has membership in some
    org where this resource exists; org_id/org_name/role describe THAT
    org (not necessarily the user's currently-active org)."""
    accessible: bool
    org_id: Optional[uuid.UUID] = None
    org_name: Optional[str] = None
    role: Optional[str] = None  # MembershipRole values
