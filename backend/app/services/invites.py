"""Invite service — token generation, create, accept.

Token storage: SHA-256 of the plaintext. Plaintext lives in the email
URL exactly once; the server never sees it again. Verification compares
hash(provided) against token_hash. DB compromise alone doesn't reveal
active tokens.

Idempotency on create: if a non-revoked / non-accepted / non-expired
invite already exists for (org, email), it's revoked first and
replaced with a fresh token. The partial unique index
ix_invites_pending guarantees at most one pending row per (org, email)
at any moment, but enforcing this in the service layer gives us a
clearer error than an IntegrityError.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.invite import Invite, InviteStatus
from app.models.membership import Membership, MembershipRole
from app.models.user import User


# 32 bytes → 43 url-safe base64 chars. 256 bits of entropy is plenty
# for an invite token; the partial unique index + per-token expiry
# means online-bruteforce isn't feasible.
TOKEN_BYTES = 32


def generate_token() -> tuple[str, str]:
    """Returns (plaintext_token, sha256_hex_hash)."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, hash_token(token)


def hash_token(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# create_invite
# ---------------------------------------------------------------------------
class InviteServiceError(Exception):
    """Raised on any user-visible invite failure (already a member,
    already invited, etc.). The router translates to 400."""


async def create_invite(
    session: AsyncSession,
    *,
    org_id: UUID,
    invited_by: UUID,
    email: str,
    role: MembershipRole,
) -> tuple[Invite, str]:
    """Create or replace an invite for (org, email). Returns
    (invite_row, plaintext_token). Caller is responsible for the
    commit and for emailing the plaintext token.

    Raises InviteServiceError if the email already belongs to a
    member of the org. Existing pending invites for the same (org,
    email) are revoked atomically before the new row is inserted.
    """
    email = email.strip().lower()
    now = datetime.utcnow()

    # Guardrail 1: not already a member of this org.
    member_check = await session.execute(
        select(Membership)
        .join(User, Membership.user_id == User.id)
        .where(Membership.org_id == org_id)
        .where(User.email == email)
    )
    if member_check.scalar_one_or_none() is not None:
        raise InviteServiceError(
            f"{email} is already a member of this organization."
        )

    # Guardrail 2: revoke any existing pending invite. Revocation
    # cleans up the partial-unique index so the INSERT below succeeds.
    existing = await session.execute(
        select(Invite).where(
            Invite.org_id == org_id,
            Invite.email == email,
            Invite.accepted_at.is_(None),
            Invite.revoked_at.is_(None),
        )
    )
    for old in existing.scalars().all():
        old.revoked_at = now

    plaintext, token_hash = generate_token()
    expires_at = now + timedelta(seconds=settings.invite_token_lifetime_seconds)

    invite = Invite(
        org_id=org_id,
        invited_by=invited_by,
        email=email,
        role=role.value if isinstance(role, MembershipRole) else role,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(invite)
    await session.flush()  # populate invite.id for the audit row
    return invite, plaintext


# ---------------------------------------------------------------------------
# accept_invite
# ---------------------------------------------------------------------------
async def accept_invite(
    session: AsyncSession,
    *,
    plaintext_token: str,
    accepting_user: User,
) -> Invite:
    """Validate token + create the Membership in the same transaction.

    Validation sequence (all-or-nothing — first failure raises):
      1. Token must match a row by hash.
      2. Row must not be expired / revoked / already accepted.
      3. Accepting user's email must match invite.email
         (case-insensitive). Prevents invite-hijacking.
      4. Accepting user must not already be a member of the org.

    On success: invite.accepted_at, invite.accepted_by are set;
    Membership(role=invite.role) is created.

    Caller commits. Raises InviteServiceError on any failure.
    """
    token_hash = hash_token(plaintext_token)

    invite = await session.scalar(
        select(Invite).where(Invite.token_hash == token_hash)
    )
    if invite is None:
        raise InviteServiceError("Invalid or unknown invitation.")

    status = invite.status
    if status == InviteStatus.ACCEPTED:
        raise InviteServiceError("Invitation has already been accepted.")
    if status == InviteStatus.REVOKED:
        raise InviteServiceError("Invitation has been revoked.")
    if status == InviteStatus.EXPIRED:
        raise InviteServiceError("Invitation has expired. Ask for a new one.")

    if accepting_user.email.lower() != invite.email.lower():
        # Don't disclose the expected email — minor anti-fishing.
        raise InviteServiceError(
            "This invitation isn't addressed to your account."
        )

    # Already a member? (Edge case: invite was issued, then user
    # joined via another route. Idempotency: mark invite accepted
    # but don't try to insert a second Membership.)
    existing_membership = await session.scalar(
        select(Membership).where(
            Membership.user_id == accepting_user.id,
            Membership.org_id == invite.org_id,
        )
    )
    now = datetime.utcnow()
    invite.accepted_at = now
    invite.accepted_by = accepting_user.id

    if existing_membership is None:
        membership = Membership(
            user_id=accepting_user.id,
            org_id=invite.org_id,
            role=invite.role,
        )
        session.add(membership)

    return invite


# ---------------------------------------------------------------------------
# preview_invite — unauthenticated minimal info for the accept page
# ---------------------------------------------------------------------------
async def preview_invite(
    session: AsyncSession,
    *,
    plaintext_token: str,
) -> Optional[Invite]:
    """Return the invite row if the token is valid+pending, else None.
    Caller serializes only the safe fields (email, org_name, role,
    expires_at) — never the token_hash, invited_by, etc."""
    invite = await session.scalar(
        select(Invite).where(Invite.token_hash == hash_token(plaintext_token))
    )
    if invite is None:
        return None
    if invite.status != InviteStatus.PENDING:
        return None
    return invite
