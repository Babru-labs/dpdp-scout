"""User + membership schemas.

UserRead/UserCreate/UserUpdate extend fastapi-users base schemas with
our `name` field. MembershipSummary is the row shape returned by
GET /api/users/me/memberships (for the frontend workspace switcher).
"""
from __future__ import annotations

import uuid
from typing import Optional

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
