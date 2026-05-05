# NOTE: This module uses `app.db.session.async_session_factory` via
# late-binding (module-attribute access on app.db.session) rather
# than `from app.db.session import async_session_factory`. This is
# deliberate: tests monkeypatch the module attribute, and a top-level
# `from` import would freeze the original factory at import time.
# If you change this to a `from` import, the test suite will silently
# connect to the wrong DB. See conftest.py test_engine fixture.
"""record_audit — append-only audit log writer.

Two modes:
  - **atomic** — caller passes its own `session`; the audit row is
    added to that session and the caller commits. Use this when the
    audit event must succeed/fail together with the action being
    audited (e.g., creating a connection AND its audit record).
  - **standalone** — caller does not pass a session; record_audit
    opens its own session and commits. Use this for incidental events
    (login, async background work) where audit failure shouldn't
    block the action.

Invariant: `record_audit` NEVER raises. If the audit write fails, we
log it and continue. Losing an audit event hurts less than losing the
underlying action.
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import session as _db_session
from app.models.audit_event import AuditCategory, AuditEvent

logger = logging.getLogger(__name__)

_UA_MAX = 512


async def record_audit(
    *,
    session: Optional[AsyncSession] = None,
    org_id: UUID,
    actor_user_id: Optional[UUID] = None,
    actor_label: Optional[str] = None,
    event_category: AuditCategory,
    event_type: str,
    resource_type: Optional[str] = None,
    resource_id: Optional[UUID] = None,
    metadata: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> None:
    """Append an audit event. Never raises (logs internally and returns).

    Pass `session` for atomic mode (caller commits). Omit it for
    standalone mode (this helper opens + commits its own session).
    """
    try:
        ip_address: Optional[str] = None
        user_agent: Optional[str] = None
        if request is not None:
            ip_address = _client_ip(request)
            ua = request.headers.get("user-agent")
            user_agent = ua[:_UA_MAX] if ua else None

        event = AuditEvent(
            org_id=org_id,
            actor_user_id=actor_user_id,
            actor_label=actor_label,
            event_category=event_category.value if isinstance(event_category, AuditCategory) else event_category,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
            ip_address=ip_address,
            user_agent=user_agent,
        )

        if session is not None:
            session.add(event)
            # Caller commits. We don't flush here either — let the
            # caller batch the writes for performance.
        else:
            async with _db_session.async_session_factory() as s:
                s.add(event)
                await s.commit()
    except Exception:
        # Don't propagate. The audited action matters more than the
        # audit record. We log via the standard logger; once an
        # error-tracker is wired up at deploy time it'll pick this
        # up via its logging integration.
        logger.exception(
            "audit.record_failed org_id=%s event_type=%s",
            org_id, event_type,
        )


def _client_ip(request: Request) -> Optional[str]:
    """Trust X-Forwarded-For if present (behind proxy/CDN), otherwise
    fall back to client.host. Take the LEFT-MOST IP from XFF — that's
    the original client; subsequent entries are intermediate proxies."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else None
