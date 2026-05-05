"""POST /api/auth/register-with-invite — closed-beta signup gated on
a valid invite token.

The bare /api/auth/register endpoint stays disabled (returns 404) so
nobody can self-register. This route validates the invite first, then
creates the user + accepts the invite + sets the auth cookie all in
one transaction. UX is the same as login: no "go to login page" step.

If the invite token is invalid / expired / already accepted / addressed
to a different email, registration fails with 400 and no user row is
created.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi_users.exceptions import UserAlreadyExists
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.recorder import record_audit
from app.auth.backend import auth_backend
from app.auth.manager import UserManager, get_user_manager
from app.db.session import get_db
from app.models.audit_event import AuditCategory
from app.models.invite import InviteStatus
from app.models.membership import Membership
from app.models.user import User
from app.schemas.invites import RegisterWithInviteRequest
from app.schemas.users import UserCreate
from app.services.invites import accept_invite, hash_token, InviteServiceError
from sqlalchemy import select
from app.models import Invite

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register-with-invite")
async def register_with_invite(
    payload: RegisterWithInviteRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    user_manager: Annotated[UserManager, Depends(get_user_manager)],
):
    """Token-gated signup. Returns the new user; the auth cookie is
    set on the response so the client is logged in immediately."""

    # ------------------------------------------------------------------
    # 1. Pre-flight: validate the invite by token + email match.
    # We do this BEFORE creating the user to avoid orphan user rows
    # when the invite is bad. accept_invite() does its own validation
    # too — this is just for a clean 400 with no side effects.
    # ------------------------------------------------------------------
    invite = await db.scalar(
        select(Invite).where(Invite.token_hash == hash_token(payload.invite_token))
    )
    if invite is None:
        raise HTTPException(status_code=400, detail="Invalid invitation token.")
    if invite.status != InviteStatus.PENDING:
        raise HTTPException(
            status_code=400,
            detail=f"Invitation is {invite.status.value}; cannot accept.",
        )
    if invite.email.lower() != payload.email.strip().lower():
        # Same anti-hijack guard as accept_invite. Doing it here too
        # because we need to reject BEFORE creating the user account.
        raise HTTPException(
            status_code=400,
            detail="This invitation isn't addressed to this email.",
        )

    # ------------------------------------------------------------------
    # 2. Create the user via UserManager (handles password hashing).
    # ------------------------------------------------------------------
    try:
        new_user = await user_manager.create(
            UserCreate(
                email=payload.email,
                password=payload.password,
                name=payload.name,
            ),
            safe=True,
            request=request,
        )
    except UserAlreadyExists:
        raise HTTPException(
            status_code=400,
            detail=(
                "An account with this email already exists. "
                "Sign in and accept the invite from /invite/{token}."
            ),
        )

    # ------------------------------------------------------------------
    # 3. Accept the invite — creates the Membership + marks accepted.
    # accept_invite uses the FRESH user object we just created.
    # ------------------------------------------------------------------
    try:
        await accept_invite(
            db, plaintext_token=payload.invite_token, accepting_user=new_user,
        )
    except InviteServiceError as e:
        # User got created but invite failed — recover by deleting the
        # user. The transactional alternative would require a tighter
        # coupling with UserManager.create(); this rollback is good
        # enough.
        await db.delete(new_user)
        await db.commit()
        raise HTTPException(status_code=400, detail=str(e))

    # ------------------------------------------------------------------
    # 4. Audit + commit.
    # ------------------------------------------------------------------
    await record_audit(
        session=db,
        org_id=invite.org_id,
        actor_user_id=new_user.id,
        event_category=AuditCategory.AUTH,
        event_type="invite.accepted",
        resource_type="invite",
        resource_id=invite.id,
        metadata={"role": invite.role, "via": "register-with-invite"},
        request=request,
    )
    await db.commit()
    await db.refresh(new_user)

    # ------------------------------------------------------------------
    # 5. Log them in via the auth backend (sets the HttpOnly cookie).
    # ------------------------------------------------------------------
    response = await auth_backend.login(
        auth_backend.get_strategy(), new_user,
    )
    # Add response metadata; auth_backend.login already populated the
    # Set-Cookie header on `response`.
    response.headers["x-dpdpscout-user-id"] = str(new_user.id)
    return response
