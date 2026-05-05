"""Pydantic schemas for /api/invites and /api/auth/register-with-invite."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.invite import InviteStatus
from app.models.membership import MembershipRole


class InviteCreateRequest(BaseModel):
    email: EmailStr
    role: MembershipRole


class InviteResponse(BaseModel):
    id: UUID
    email: str
    role: MembershipRole
    status: InviteStatus
    expires_at: datetime
    created_at: datetime
    invited_by_email: Optional[str] = None  # joined for UI

    model_config = ConfigDict(from_attributes=True)


class InvitePreviewResponse(BaseModel):
    """Minimal info exposed at the unauthenticated preview endpoint.

    Token authenticates the request — we don't expose the token itself
    or any actor info. Just enough for the signup page to pre-fill the
    form and explain what the user is being invited to.
    """
    email: EmailStr
    org_name: str
    role: MembershipRole
    expires_at: datetime


class InviteAcceptRequest(BaseModel):
    token: str = Field(min_length=1)


class RegisterWithInviteRequest(BaseModel):
    """POST /api/auth/register-with-invite body."""
    email: EmailStr
    password: str = Field(min_length=8)
    name: Optional[str] = None
    invite_token: str = Field(min_length=1)
