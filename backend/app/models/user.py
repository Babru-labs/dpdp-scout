"""User model — fastapi-users-backed.

Note on UUIDs: SQLAlchemyBaseUserTableUUID provides `id: UUID` with
default = uuid.uuid4. Every other table in this app uses uuid6.uuid7 for
time-ordered IDs. Accepting the inconsistency for users specifically
because fastapi-users' base classes don't expose a clean swap point.
The two ID schemes coexist fine — they're both 16-byte UUID values,
just generated differently.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

# Import directly from `fastapi_users_db_sqlalchemy` rather than the
# `fastapi_users.db` re-export. Reason: when oauth_account.py triggers
# the SQLAlchemy adapter import first, `fastapi_users.db.__init__`
# only partially loads (its conditional re-export block is skipped
# while it's mid-init from a transitive import), and a subsequent
# `from fastapi_users.db import SQLAlchemyBaseUserTableUUID` fails.
# Using the lower-level path sidesteps the cycle entirely.
from fastapi_users_db_sqlalchemy import SQLAlchemyBaseUserTableUUID
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.membership import Membership
    from app.models.oauth_account import OAuthAccount


class User(SQLAlchemyBaseUserTableUUID, TimestampMixin, SoftDeleteMixin, Base):
    """Application user.

    SQLAlchemyBaseUserTableUUID provides:
      id (UUID, primary_key, default=uuid.uuid4)
      email (String(320), unique, indexed)
      hashed_password (String(1024))
      is_active (Boolean, default True)
      is_superuser (Boolean, default False)
      is_verified (Boolean, default False)  — not gated on in Level 1

    We add: name, plus the timestamp + soft-delete columns from mixins.
    """
    __tablename__ = "users"

    name: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    # fastapi-users' SQLAlchemyUserDatabase joins this in when the OAuth
    # adapter is wired up. lazy="joined" matches the upstream example —
    # avoids an N+1 on every login that goes through the OAuth path.
    oauth_accounts: Mapped[list["OAuthAccount"]] = relationship(
        "OAuthAccount", lazy="joined", cascade="all, delete-orphan",
    )
