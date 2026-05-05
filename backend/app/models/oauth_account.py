"""OAuthAccount — fastapi-users-managed link between a User and an
external OAuth provider (Google for now).

`SQLAlchemyBaseOAuthAccountTableUUID` provides the canonical column
shape that fastapi-users expects (id, oauth_name, access_token,
expires_at, refresh_token, account_id, account_email).

NOTE on the user_id override below: the base class hardcodes
`ForeignKey("user.id", ...)` (singular), but our User model uses
`__tablename__ = "users"` (plural — consistent with every other
table in this app). We override `user_id` here to point at the
actual table. Without this, ORM lookups raise NoReferencedTableError
at first use.

`associate_by_email=True` on the OAuth router (app/auth/users.py)
means a user signing in with Google whose email matches an existing
email+password account inherits that account (a new OAuthAccount row
links the two). Security note documented in the prompt 8 trade-offs.
"""
from __future__ import annotations

import uuid

from fastapi_users_db_sqlalchemy import SQLAlchemyBaseOAuthAccountTableUUID
from fastapi_users_db_sqlalchemy.generics import GUID
from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class OAuthAccount(SQLAlchemyBaseOAuthAccountTableUUID, Base):
    # Explicit override — `SQLAlchemyBaseOAuthAccountTableUUID` defaults
    # __tablename__ to "oauth_account" (singular) but migration 0011
    # created "oauth_accounts" (plural, matching every other table in
    # this app). Without this override, every user lookup blows up
    # with `relation "oauth_account" does not exist` because the
    # OAuthAccount relationship is loaded eagerly via lazy="joined".
    __tablename__ = "oauth_accounts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="cascade"),
        nullable=False,
    )
