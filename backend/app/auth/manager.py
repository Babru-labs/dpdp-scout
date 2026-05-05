"""UserManager — lifecycle hooks (register, login, forgot-password, reset).

Password reset email is sent via the EmailSender abstraction. With no
RESEND_API_KEY configured (dev), StubSender logs the reset URL to stderr
so developers can copy it into the browser without setting up Resend.

Audit hooks: on_after_login + the password-reset pair emit audit
events. Two are deliberately NOT emitted today:
  - login.failed — fastapi-users 15.x does not expose
    on_after_login_failed. Adding it requires either a fork or a
    custom login route shim. Defer; the success-side login event
    is the more useful signal anyway.
  - logout — same situation: no on_after_logout hook in 15.x.
    Defer until either upstream adds it or we wrap the logout route.
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import Depends, Request
from fastapi_users import BaseUserManager, UUIDIDMixin
# Direct adapter import (see app/models/user.py for why we avoid the
# fastapi_users.db re-export path).
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from sqlalchemy import select

from app.audit.recorder import record_audit
from app.auth.db import get_user_db
from app.config import settings
from app.db import session as _db_session
from app.email.sender import get_email_sender
from app.email.templates import password_reset_email
from app.models.audit_event import AuditCategory
from app.models.membership import Membership
from app.models.user import User

logger = logging.getLogger(__name__)


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    # fastapi-users uses these for the embedded reset / verification JWTs.
    # Reusing settings.jwt_secret keeps secret rotation a single change.
    reset_password_token_secret = settings.jwt_secret
    verification_token_secret = settings.jwt_secret  # not gated on in L1

    async def on_after_register(
        self, user: User, request: Optional[Request] = None
    ) -> None:
        logger.info("auth.user_registered email=%s id=%s", user.email, user.id)
        # Self-registration is currently disabled (closed-beta); when it
        # re-opens we'll attribute auth.user_registered to the new user's
        # first membership in the on_after_register hook.

    async def on_after_login(
        self,
        user: User,
        request: Optional[Request] = None,
        response=None,
    ) -> None:
        """Emit auth.login per membership.

        A user can be in multiple orgs; the login is genuinely "for"
        all of them until the user picks one via X-Org-Id. So the
        audit row goes to every org they belong to. Saves us from
        having to reconcile post-hoc when a user later switches orgs.
        """
        async with _db_session.async_session_factory() as s:
            result = await s.execute(
                select(Membership).where(Membership.user_id == user.id)
            )
            memberships = list(result.scalars().all())

        for m in memberships:
            await record_audit(
                org_id=m.org_id,
                actor_user_id=user.id,
                event_category=AuditCategory.AUTH,
                event_type="auth.login",
                metadata={"email": user.email},
                request=request,
            )

    async def on_after_forgot_password(
        self, user: User, token: str, request: Optional[Request] = None
    ) -> None:
        reset_url = f"{settings.app_url}/reset-password?token={token}"
        logger.info(
            "auth.forgot_password email=%s reset_url=%s",
            user.email, reset_url,
        )
        sender = get_email_sender()
        html, text = password_reset_email(name=user.name, reset_url=reset_url)
        try:
            await sender.send(
                to=user.email,
                subject="Reset your DPDP Scout password",
                html=html,
                text=text,
            )
        except Exception as e:
            # Never crash the forgot-password flow on email-send failure;
            # the user still sees a generic 202 from fastapi-users.
            logger.error("auth.email_send_failed email=%s error=%s", user.email, e)

        # Audit per membership — same reasoning as on_after_login.
        async with _db_session.async_session_factory() as s:
            result = await s.execute(
                select(Membership).where(Membership.user_id == user.id)
            )
            memberships = list(result.scalars().all())
        for m in memberships:
            await record_audit(
                org_id=m.org_id,
                actor_user_id=user.id,
                event_category=AuditCategory.AUTH,
                event_type="auth.password_reset.requested",
                metadata={"email": user.email},
                request=request,
            )

    async def on_after_reset_password(
        self, user: User, request: Optional[Request] = None
    ) -> None:
        logger.info("auth.password_reset email=%s id=%s", user.email, user.id)
        async with _db_session.async_session_factory() as s:
            result = await s.execute(
                select(Membership).where(Membership.user_id == user.id)
            )
            memberships = list(result.scalars().all())
        for m in memberships:
            await record_audit(
                org_id=m.org_id,
                actor_user_id=user.id,
                event_category=AuditCategory.AUTH,
                event_type="auth.password_reset.completed",
                metadata={"email": user.email},
                request=request,
            )


async def get_user_manager(
    user_db: SQLAlchemyUserDatabase = Depends(get_user_db),
):
    yield UserManager(user_db)
