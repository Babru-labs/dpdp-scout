"""Email sending abstraction.

Two implementations:
  - ResendSender: real send via Resend SDK (sync; wrapped in to_thread)
  - StubSender:   logs to stderr; used when RESEND_API_KEY is unset and in tests

`get_email_sender()` picks based on settings — call it per request, not at
module load, so tests can monkeypatch settings.resend_api_key.
"""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod

from app.config import settings

logger = logging.getLogger(__name__)


class EmailSender(ABC):
    @abstractmethod
    async def send(self, to: str, subject: str, html: str, text: str) -> None: ...


class ResendSender(EmailSender):
    def __init__(self, api_key: str, from_email: str):
        # Lazy-import resend so tests that never use it don't pay the SDK
        # import cost; also keeps the dep optional at runtime.
        import resend

        resend.api_key = api_key
        self._resend = resend
        self._from = from_email

    async def send(self, to: str, subject: str, html: str, text: str) -> None:
        # resend SDK is sync; run in threadpool to keep the event loop free.
        await asyncio.to_thread(
            self._resend.Emails.send,
            {
                "from": self._from,
                "to": [to],
                "subject": subject,
                "html": html,
                "text": text,
            },
        )


class StubSender(EmailSender):
    """Logs emails to stderr instead of sending. Used in dev when
    RESEND_API_KEY is unset, and in tests."""

    async def send(self, to: str, subject: str, html: str, text: str) -> None:
        logger.warning(
            "EMAIL STUB to=%s subject=%r\n----- text body -----\n%s\n---------------------",
            to, subject, text,
        )


def get_email_sender() -> EmailSender:
    if settings.resend_api_key:
        return ResendSender(
            api_key=settings.resend_api_key,
            from_email=settings.resend_from_email,
        )
    return StubSender()
