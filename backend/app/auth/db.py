"""SQLAlchemy adapter for fastapi-users — yields a UserDatabase per request.

The OAuth router registers OAuthAccount with the adapter so the
adapter can create / link OAuthAccount rows during the OAuth callback.
A user signing in with Google whose email matches an existing
email+password account will be ASSOCIATED (not duplicated) — see
`associate_by_email=True` in app/auth/users.py.
"""
from collections.abc import AsyncGenerator

from fastapi import Depends
# Import directly from the SQLAlchemy adapter package — see the
# matching note in app/models/user.py for the partial-init reason.
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.oauth_account import OAuthAccount
from app.models.user import User


async def get_user_db(
    session: AsyncSession = Depends(get_db),
) -> AsyncGenerator[SQLAlchemyUserDatabase, None]:
    yield SQLAlchemyUserDatabase(session, User, OAuthAccount)
