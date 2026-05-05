"""Pure-ish unit tests for app/services/invites.py.

Token generation, hash determinism, create_invite happy path +
guardrails (already-member, replace-existing-pending), accept_invite
happy path + each rejection branch.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import Invite, Membership, Organization, User
from app.services.invites import (
    InviteServiceError,
    accept_invite,
    create_invite,
    generate_token,
    hash_token,
    preview_invite,
)


async def _seed_org_and_user(test_engine, *, email: str = "owner@example.com"):
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"invite-{uuid6.uuid7()}")
        s.add(org)
        await s.flush()
        user = User(
            email=email,
            hashed_password="$argon2id$dummy",
            is_active=True,
            is_superuser=False,
            is_verified=True,
            name="Owner",
        )
        s.add(user)
        await s.flush()
        s.add(Membership(user_id=user.id, org_id=org.id, role="admin"))
        await s.commit()
        for o in (org, user):
            await s.refresh(o)
            s.expunge(o)
        return org, user


# ---------------------------------------------------------------------------
# Token utilities
# ---------------------------------------------------------------------------
class TestTokens:
    def test_generate_token_returns_url_safe_43_chars(self):
        plaintext, h = generate_token()
        assert len(plaintext) == 43  # base64-urlsafe of 32 bytes
        assert all(c.isalnum() or c in "-_" for c in plaintext)
        assert len(h) == 64  # sha256 hex digest

    def test_hash_token_is_deterministic(self):
        token = "the-quick-brown-fox"
        assert hash_token(token) == hash_token(token)
        # Different inputs → different hashes
        assert hash_token(token) != hash_token(token + "x")

    def test_generate_token_hashes_match(self):
        plaintext, h = generate_token()
        assert h == hash_token(plaintext)


# ---------------------------------------------------------------------------
# create_invite
# ---------------------------------------------------------------------------
class TestCreateInvite:
    async def test_happy_path_creates_pending(self, test_engine):
        org, user = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            invite, plaintext = await create_invite(
                s, org_id=org.id, invited_by=user.id,
                email="new@example.com", role="member",
            )
            await s.commit()
            assert invite.status.value == "pending"
            assert invite.email == "new@example.com"
            assert invite.role == "member"
            # Plaintext is the only place we'll ever see the token
            assert hash_token(plaintext) == invite.token_hash
            assert invite.token_hash != plaintext  # must be hashed

    async def test_rejects_when_email_already_in_org(self, test_engine):
        org, user = await _seed_org_and_user(test_engine, email="existing@example.com")
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            with pytest.raises(InviteServiceError, match="already a member"):
                await create_invite(
                    s, org_id=org.id, invited_by=user.id,
                    email="existing@example.com", role="member",
                )

    async def test_replaces_existing_pending_invite(self, test_engine):
        """Re-inviting the same email revokes the old pending invite +
        creates a new one with a fresh token."""
        org, user = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            inv1, t1 = await create_invite(
                s, org_id=org.id, invited_by=user.id,
                email="dup@example.com", role="viewer",
            )
            await s.commit()
            inv2, t2 = await create_invite(
                s, org_id=org.id, invited_by=user.id,
                email="dup@example.com", role="member",
            )
            await s.commit()

            # Old invite is now revoked, new one is pending
            await s.refresh(inv1)
            assert inv1.status.value == "revoked"
            assert inv2.status.value == "pending"
            assert t1 != t2

    async def test_email_normalized_to_lower(self, test_engine):
        org, user = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            invite, _ = await create_invite(
                s, org_id=org.id, invited_by=user.id,
                email="UPPER@EXAMPLE.COM", role="viewer",
            )
            await s.commit()
            assert invite.email == "upper@example.com"


# ---------------------------------------------------------------------------
# accept_invite
# ---------------------------------------------------------------------------
class TestAcceptInvite:
    async def test_happy_path_creates_membership(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            _, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="invitee@example.com", role="member",
            )
            await s.commit()

            # Build the recipient user separately
            invitee = User(
                email="invitee@example.com",
                hashed_password="$argon2id$dummy",
                is_active=True, is_superuser=False, is_verified=True,
            )
            s.add(invitee)
            await s.commit()
            await s.refresh(invitee)

            invite = await accept_invite(
                s, plaintext_token=token, accepting_user=invitee,
            )
            await s.commit()

            assert invite.status.value == "accepted"
            assert invite.accepted_by == invitee.id
            # Membership now exists
            from sqlalchemy import select
            m = await s.scalar(select(Membership).where(
                Membership.user_id == invitee.id, Membership.org_id == org.id,
            ))
            assert m is not None
            assert m.role == "member"

    async def test_rejects_unknown_token(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            with pytest.raises(InviteServiceError, match="Invalid"):
                await accept_invite(
                    s, plaintext_token="nope", accepting_user=owner,
                )

    async def test_rejects_revoked(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            invite, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="rev@example.com", role="viewer",
            )
            invite.revoked_at = datetime.utcnow()
            await s.commit()
            invitee = User(
                email="rev@example.com",
                hashed_password="$argon2id$dummy",
                is_active=True, is_superuser=False, is_verified=True,
            )
            s.add(invitee)
            await s.commit()
            await s.refresh(invitee)

            with pytest.raises(InviteServiceError, match="revoked"):
                await accept_invite(
                    s, plaintext_token=token, accepting_user=invitee,
                )

    async def test_rejects_expired(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            invite, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="exp@example.com", role="viewer",
            )
            invite.expires_at = datetime.utcnow() - timedelta(hours=1)
            await s.commit()
            invitee = User(
                email="exp@example.com",
                hashed_password="$argon2id$dummy",
                is_active=True, is_superuser=False, is_verified=True,
            )
            s.add(invitee)
            await s.commit()
            await s.refresh(invitee)

            with pytest.raises(InviteServiceError, match="expired"):
                await accept_invite(
                    s, plaintext_token=token, accepting_user=invitee,
                )

    async def test_rejects_email_mismatch(self, test_engine):
        """Anti-hijack: the accepting user's email must match the invite's."""
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            _, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="alice@example.com", role="viewer",
            )
            await s.commit()
            wrong_user = User(
                email="bob@example.com",
                hashed_password="$argon2id$dummy",
                is_active=True, is_superuser=False, is_verified=True,
            )
            s.add(wrong_user)
            await s.commit()
            await s.refresh(wrong_user)

            with pytest.raises(InviteServiceError, match="addressed"):
                await accept_invite(
                    s, plaintext_token=token, accepting_user=wrong_user,
                )


# ---------------------------------------------------------------------------
# preview_invite
# ---------------------------------------------------------------------------
class TestPreviewInvite:
    async def test_pending_returns_invite(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            _, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="prev@example.com", role="viewer",
            )
            await s.commit()
            preview = await preview_invite(s, plaintext_token=token)
            assert preview is not None
            assert preview.email == "prev@example.com"

    async def test_unknown_token_returns_none(self, test_engine):
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            preview = await preview_invite(s, plaintext_token="bogus")
            assert preview is None

    async def test_revoked_returns_none(self, test_engine):
        org, owner = await _seed_org_and_user(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            invite, token = await create_invite(
                s, org_id=org.id, invited_by=owner.id,
                email="rev2@example.com", role="viewer",
            )
            invite.revoked_at = datetime.utcnow()
            await s.commit()
            preview = await preview_invite(s, plaintext_token=token)
            assert preview is None
