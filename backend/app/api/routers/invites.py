"""Invites router — admins create / list / revoke / resend; recipients
preview (unauth) and accept.

RBAC matrix:
  POST   /api/invites                  admin   (per-org)
  GET    /api/invites                  admin
  POST   /api/invites/{id}/revoke      admin
  POST   /api/invites/{id}/resend      admin
  POST   /api/invites/accept           any authenticated user
  GET    /api/invites/preview/{token}  unauthenticated  ← deliberate

Why preview is unauthenticated: the recipient clicks the email link
and hasn't signed up yet. The token itself authenticates the request;
exposing only (email, org_name, role, expires_at) is acceptable for a
high-entropy single-use token.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import current_membership, parse_uuid, require_role
from app.audit.recorder import record_audit
from app.auth.users import current_user
from app.config import settings
from app.db.session import get_db
from app.email.sender import get_email_sender
from app.email.templates import invite_email
from app.models import Invite, Membership, Organization, User
from app.models.audit_event import AuditCategory
from app.models.invite import InviteStatus
from app.models.membership import MembershipRole
from app.schemas.invites import (
    InviteAcceptRequest,
    InviteCreateRequest,
    InvitePreviewResponse,
)
from app.services.invites import (
    InviteServiceError,
    accept_invite,
    create_invite,
    generate_token,
    hash_token,
    preview_invite,
)

router = APIRouter(prefix="/api/invites", tags=["invites"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _send_invite_email(
    invite: Invite, plaintext_token: str, inviter: User, org: Organization,
) -> None:
    """Render + send the invite email. Failures are logged but never
    propagated — the invite row is already committed; the admin can
    re-send if delivery failed."""
    accept_url = f"{settings.app_url}/invite/{plaintext_token}"
    html, text = invite_email(
        inviter_name=inviter.name,
        inviter_email=inviter.email,
        org_name=org.name,
        invited_email=invite.email,
        accept_url=accept_url,
        role=invite.role,
        expires_at_iso=invite.expires_at.isoformat() + "Z",
    )
    sender = get_email_sender()
    try:
        await sender.send(
            to=invite.email,
            subject=f"You're invited to {org.name} on DPDP Scout",
            html=html,
            text=text,
        )
    except Exception:
        # Don't fail the API call on email-send failure. Admin sees the
        # invite as "Pending" in the UI and can hit Resend.
        import logging
        logging.getLogger(__name__).exception(
            "invite.email_send_failed invite_id=%s email=%s",
            invite.id, invite.email,
        )


def _serialize_invite(invite: Invite, inviter_email: str | None = None) -> dict:
    return {
        "id": str(invite.id),
        "email": invite.email,
        "role": invite.role,
        "status": invite.status.value,
        "expires_at": invite.expires_at.isoformat(),
        "created_at": invite.created_at.isoformat() if invite.created_at else None,
        "invited_by_email": inviter_email,
    }


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------
@router.post("", status_code=201)
async def create_invite_endpoint(
    payload: InviteCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    try:
        invite, plaintext = await create_invite(
            db,
            org_id=membership.org_id,
            invited_by=membership.user_id,
            email=payload.email,
            role=payload.role,
        )
    except InviteServiceError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Audit BEFORE commit so it's atomic with the invite row.
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.AUTH,
        event_type="invite.created",
        resource_type="invite",
        resource_id=invite.id,
        metadata={
            "target_email": invite.email,
            "target_role": invite.role,
            # NEVER log the token. The hash is in the row already.
        },
        request=request,
    )
    await db.commit()
    await db.refresh(invite)

    # Look up org + inviter for the email rendering.
    org = await db.get(Organization, membership.org_id)
    inviter = await db.get(User, membership.user_id)
    await _send_invite_email(invite, plaintext, inviter, org)

    return _serialize_invite(invite, inviter_email=inviter.email if inviter else None)


@router.get("")
async def list_invites_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """List ALL invites for the current org (any status), newest first.
    The UI can filter client-side. ~10 invites at peak per org for
    realistic closed-beta workspaces — no need to paginate."""
    rows = await db.execute(
        select(Invite, User.email)
        .outerjoin(User, Invite.invited_by == User.id)
        .where(Invite.org_id == membership.org_id)
        .order_by(Invite.created_at.desc())
    )
    return [
        _serialize_invite(invite, inviter_email=email)
        for invite, email in rows.all()
    ]


@router.post("/{invite_id}/revoke", status_code=204)
async def revoke_invite_endpoint(
    invite_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    uid = parse_uuid(invite_id)
    invite = await db.scalar(
        select(Invite)
        .where(Invite.id == uid)
        .where(Invite.org_id == membership.org_id)
    )
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.status != InviteStatus.PENDING:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot revoke an invite in '{invite.status.value}' state.",
        )
    invite.revoked_at = datetime.utcnow()
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.AUTH,
        event_type="invite.revoked",
        resource_type="invite",
        resource_id=invite.id,
        metadata={"target_email": invite.email},
        request=request,
    )
    await db.commit()
    return None


@router.post("/{invite_id}/resend")
async def resend_invite_endpoint(
    invite_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Re-sends the invite email. If the existing token has expired,
    mints a fresh token + extends expiry; otherwise re-sends the same
    URL (the recipient may have lost the email)."""
    uid = parse_uuid(invite_id)
    invite = await db.scalar(
        select(Invite)
        .where(Invite.id == uid)
        .where(Invite.org_id == membership.org_id)
    )
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.status == InviteStatus.ACCEPTED:
        raise HTTPException(status_code=400, detail="Invite already accepted.")
    if invite.status == InviteStatus.REVOKED:
        raise HTTPException(
            status_code=400, detail="Invite was revoked. Create a new invitation.",
        )

    # Token regen path: expired invites get a fresh token + extended
    # expiry. Pending invites re-send the SAME plaintext — but we
    # don't have it server-side anymore (only the hash). So in that
    # case we ALSO mint a fresh token. This is fine: customer
    # experience is "you got a new email", and we never have to
    # reverse-derive the original token.
    plaintext, token_hash = generate_token()
    invite.token_hash = token_hash
    invite.expires_at = datetime.utcnow() + timedelta(
        seconds=settings.invite_token_lifetime_seconds,
    )
    invite.revoked_at = None  # reset — see token-regen note above

    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.AUTH,
        event_type="invite.resent",
        resource_type="invite",
        resource_id=invite.id,
        metadata={"target_email": invite.email},
        request=request,
    )
    await db.commit()
    await db.refresh(invite)

    org = await db.get(Organization, membership.org_id)
    inviter = await db.get(User, membership.user_id)
    await _send_invite_email(invite, plaintext, inviter, org)

    return _serialize_invite(invite, inviter_email=inviter.email if inviter else None)


# ---------------------------------------------------------------------------
# Recipient routes
# ---------------------------------------------------------------------------
@router.get("/preview/{token}", response_model=InvitePreviewResponse)
async def preview_invite_endpoint(
    token: str,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Unauthenticated. Returns minimal info so the signup page can
    pre-fill the form and explain what the user is being invited to.
    Token-gated; no other auth required."""
    invite = await preview_invite(db, plaintext_token=token)
    if invite is None:
        raise HTTPException(
            status_code=404, detail="Invite not found, expired, or already used.",
        )
    org = await db.get(Organization, invite.org_id)
    return {
        "email": invite.email,
        "org_name": org.name if org else "Unknown organization",
        "role": invite.role,
        "expires_at": invite.expires_at.isoformat(),
    }


@router.post("/accept")
async def accept_invite_endpoint(
    payload: InviteAcceptRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
):
    """Authenticated user accepts an invite. Email on the user's
    account must match the invite's email (case-insensitive)."""
    try:
        invite = await accept_invite(
            db,
            plaintext_token=payload.token,
            accepting_user=user,
        )
    except InviteServiceError as e:
        raise HTTPException(status_code=400, detail=str(e))

    await record_audit(
        session=db,
        org_id=invite.org_id,
        actor_user_id=user.id,
        event_category=AuditCategory.AUTH,
        event_type="invite.accepted",
        resource_type="invite",
        resource_id=invite.id,
        metadata={"role": invite.role},
        request=request,
    )
    await db.commit()
    await db.refresh(invite)
    return {
        "invite_id": str(invite.id),
        "org_id": str(invite.org_id),
        "role": invite.role,
    }
