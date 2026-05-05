"""FastAPIUsers instance + the auth dependencies imported by routers.

`current_user`             — required, active user; raises 401 if not authenticated
`current_superuser`        — required, active superuser; raises 401/403
`optional_current_user`    — returns None for unauthenticated requests

`get_oauth_router_or_none()` returns the Google-OAuth router when the
client is configured (settings.google_oauth_client_id + secret), else
None so main.py can skip mounting it.
"""
import uuid
from typing import Optional

from fastapi import APIRouter
from fastapi_users import FastAPIUsers

from app.auth.backend import auth_backend
from app.auth.manager import get_user_manager
from app.auth.oauth import google_oauth_client
from app.config import settings
from app.models.user import User

fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [auth_backend],
)

current_user = fastapi_users.current_user(active=True)
current_superuser = fastapi_users.current_user(active=True, superuser=True)
optional_current_user = fastapi_users.current_user(active=True, optional=True)


def get_oauth_router_or_none() -> Optional[APIRouter]:
    """Build the Google OAuth router, or return None if OAuth is
    unconfigured. main.py mounts only when not None."""
    if google_oauth_client is None:
        return None
    return fastapi_users.get_oauth_router(
        google_oauth_client,
        auth_backend,
        settings.jwt_secret,
        redirect_url=settings.google_oauth_redirect_url,
        # Link a Google sign-in to an existing email+password account
        # with the same email rather than creating a duplicate user.
        # Trade-off documented in the prompt 8 spec — Google has
        # already verified the email, so the only edge case is a
        # squatter who signed up with email+password on an unverified
        # email before the real owner ever logged in. We accept that
        # in closed beta.
        associate_by_email=True,
    )
