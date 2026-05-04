"""UserManager — lifecycle hooks (register, forgot-password, reset).

Password reset email is sent via the EmailSender abstraction. With no
RESEND_API_KEY configured (dev), StubSender logs the reset URL to stderr
so developers can copy it into the browser without setting up Resend.
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import Depends, Request
from fastapi_users import BaseUserManager, UUIDIDMixin
from fastapi_users.db import SQLAlchemyUserDatabase

from app.auth.db import get_user_db
from app.config import settings
from app.email.sender import get_email_sender
from app.email.templates import password_reset_email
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

    async def on_after_reset_password(
        self, user: User, request: Optional[Request] = None
    ) -> None:
        logger.info("auth.password_reset email=%s id=%s", user.email, user.id)


async def get_user_manager(
    user_db: SQLAlchemyUserDatabase = Depends(get_user_db),
):
    yield UserManager(user_db)
