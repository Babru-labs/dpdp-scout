"""Invite — one row per outstanding (or historical) invitation.

Token storage: we store ONLY the SHA-256 hash of the plaintext token.
The plaintext is generated at create time, embedded in the email URL,
and discarded server-side. DB compromise alone cannot reveal active
tokens. Verification compares hash(provided_plaintext) against
token_hash.

Status is computed (no `status` column) — derived from
(accepted_at, revoked_at, expires_at). The active uniqueness invariant
"at most one pending invite per (org, email)" is enforced in the
service layer via the partial-unique index defined in migration 0011.
"""
import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

import uuid6
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.user import User


class InviteStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"
    EXPIRED = "expired"


class Invite(TimestampMixin, Base):
    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'member', 'viewer')",
            name="ck_invites_role",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    invited_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    accepted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )

    organization: Mapped["Organization"] = relationship()
    inviter: Mapped["User"] = relationship(foreign_keys=[invited_by])
    acceptor: Mapped[Optional["User"]] = relationship(
        foreign_keys=[accepted_by]
    )

    @property
    def status(self) -> InviteStatus:
        if self.accepted_at is not None:
            return InviteStatus.ACCEPTED
        if self.revoked_at is not None:
            return InviteStatus.REVOKED
        if self.expires_at < datetime.utcnow():
            return InviteStatus.EXPIRED
        return InviteStatus.PENDING
