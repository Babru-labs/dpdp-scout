# NOTE: This module uses `app.db.session.async_session_factory` via
# late-binding (module-attribute access on app.db.session) rather
# than `from app.db.session import async_session_factory`. This is
# deliberate: tests monkeypatch the module attribute, and a top-level
# `from` import would freeze the original factory at import time.
# If you change this to a `from` import, the test suite will silently
# connect to the wrong DB. See conftest.py test_engine fixture.
"""Periodic janitor: marks stuck scans as failed.

Runs as an Arq cron job (see app/tasks/worker.py). Every minute it
queries for scans where:
    status = 'running'
AND coalesce(heartbeat_at, started_at) < (now - scan_timeout_seconds)

and flips them to status='failed' with a recognisable error_message.

The worker process owns the heartbeat. If it crashes (SIGKILL, OOM,
deploy mid-scan), the heartbeat stops; this janitor is the only
mechanism that recovers state. Without it, scans linger in 'running'
forever and the UI just shows a perpetual spinner.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from app.audit.recorder import record_audit
from app.config import settings
from app.db import session as _db_session
from app.models import Scan
from app.models.audit_event import AuditCategory

logger = logging.getLogger(__name__)


async def mark_stuck_scans_failed(ctx: dict[str, Any] | None = None) -> int:
    """Find stale 'running' scans and mark them failed. Returns the count
    flipped, mostly for observability + tests.

    `ctx` is arq's per-job context; janitor doesn't use it but the arg
    keeps this callable as a valid arq cron coroutine. Tests call with
    ctx=None.
    """
    timeout_s = settings.scan_timeout_seconds
    threshold = datetime.utcnow() - timedelta(seconds=timeout_s)

    # Resolve the session factory at call time, not import time — tests
    # monkeypatch app.db.session.async_session_factory, and a top-level
    # `from ... import async_session_factory` would freeze the original.
    async with _db_session.async_session_factory() as session:
        # coalesce(heartbeat_at, started_at) — first scan tick may not
        # have heartbeated yet, so fall back to started_at to catch
        # workers that crashed before the first heartbeat.
        stmt = select(Scan).where(
            Scan.status == "running",
            func.coalesce(Scan.heartbeat_at, Scan.started_at) < threshold,
        )
        result = await session.execute(stmt)
        stuck = list(result.scalars().all())

        for scan in stuck:
            scan.status = "failed"
            scan.completed_at = datetime.utcnow()
            scan.error_message = (
                f"Scan timed out — no heartbeat for over {timeout_s}s. "
                "The worker process may have crashed or been restarted."
            )
            await record_audit(
                session=session,
                org_id=scan.org_id,
                actor_user_id=None,
                actor_label="system:janitor",
                event_category=AuditCategory.SCAN,
                event_type="scan.timed_out",
                resource_type="scan",
                resource_id=scan.id,
                metadata={
                    "timeout_seconds": timeout_s,
                    "last_heartbeat_at": (
                        scan.heartbeat_at.isoformat()
                        if scan.heartbeat_at else None
                    ),
                },
            )
            logger.warning(
                "janitor.marked_failed scan_id=%s last_heartbeat=%s started_at=%s",
                scan.id, scan.heartbeat_at, scan.started_at,
            )

        if stuck:
            await session.commit()

        return len(stuck)
