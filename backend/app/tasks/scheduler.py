# NOTE: This module uses `app.db.session.async_session_factory` via
# late-binding (module-attribute access on app.db.session) rather
# than `from app.db.session import async_session_factory`. This is
# deliberate: tests monkeypatch the module attribute, and a top-level
# `from` import would freeze the original factory at import time.
# If you change this to a `from` import, the test suite will silently
# connect to the wrong DB. See conftest.py test_engine fixture.
"""Arq cron: enqueue scheduled scans.

Runs once a minute. Selects every active schedule whose next_run_at
has passed, creates a Scan row in 'running' state with
triggered_by='schedule', enqueues run_scan_job, advances the
schedule's next_run_at and last_run_at.

Defensive checks:
  * skip schedules whose connection has no role_arn (unverified)
  * skip schedules whose connection already has a running scan —
    don't pile up jobs if the worker is wedged
  * still ADVANCE the schedule in the skip case, so the next minute
    doesn't try to enqueue the same backlog forever

Missed runs are NOT backfilled. If the worker was down for 3 days,
all 3 missed scheduled scans are silently skipped — `advance_schedule`
walks past `now`, not past `next_run_at`. Rationale documented in the
prompt 5 spec ("KNOWN TRADEOFFS").
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.audit.recorder import record_audit
from app.db import session as _db_session
from app.models import AWSConnection, Scan, ScanSchedule
from app.models.audit_event import AuditCategory
from app.services.schedule_advance import advance_schedule

logger = logging.getLogger(__name__)


async def enqueue_due_scans(ctx: dict[str, Any] | None = None) -> int:
    """Find due scan schedules and enqueue scans. Returns count enqueued
    (also useful for tests + observability).

    `ctx` is arq's per-job context — it carries the worker's redis pool
    under the 'redis' key. Tests pass a hand-built ctx with a mock
    enqueue_job.
    """
    arq_pool = (ctx or {}).get("redis")
    if arq_pool is None:
        logger.error("scheduler.no_arq_pool — ctx missing 'redis'")
        return 0

    now = datetime.utcnow()
    enqueued = 0

    async with _db_session.async_session_factory() as session:
        # Due schedules + their connections in one query. Index on
        # next_run_at filtered by (deleted_at IS NULL AND paused = FALSE)
        # makes this cheap.
        stmt = (
            select(ScanSchedule, AWSConnection)
            .join(AWSConnection, ScanSchedule.connection_id == AWSConnection.id)
            .where(
                ScanSchedule.paused.is_(False),
                ScanSchedule.deleted_at.is_(None),
                ScanSchedule.next_run_at <= now,
                AWSConnection.role_arn.isnot(None),
                AWSConnection.deleted_at.is_(None),
            )
        )
        result = await session.execute(stmt)

        for schedule, connection in result.all():
            # Already-running guard: don't queue a second scan if the
            # previous one is still in flight (or stuck pending janitor).
            running = await session.scalar(
                select(Scan.id)
                .where(
                    Scan.connection_id == connection.id,
                    Scan.status == "running",
                )
                .limit(1)
            )
            if running is not None:
                logger.info(
                    "scheduler.skipped_running connection_id=%s schedule_id=%s",
                    connection.id, schedule.id,
                )
                # Still advance — otherwise we re-evaluate the same row
                # next minute and never get unstuck.
                schedule.next_run_at = advance_schedule(schedule, now=now)
                continue

            scan = Scan(
                org_id=schedule.org_id,
                connection_id=connection.id,
                status="running",
                started_at=now,
                triggered_by="schedule",
                # triggered_by_user_id intentionally NULL — the cron is
                # the actor, not a user.
                errors=[],
            )
            session.add(scan)
            await session.flush()  # populate scan.id

            await record_audit(
                session=session,
                org_id=schedule.org_id,
                actor_user_id=None,
                actor_label="system:scheduler",
                event_category=AuditCategory.SCAN,
                event_type="scan.triggered",
                resource_type="scan",
                resource_id=scan.id,
                metadata={
                    "schedule_id": str(schedule.id),
                    "connection_id": str(connection.id),
                    "sample_size": schedule.sample_size,
                    "triggered_by": "schedule",
                },
            )

            await arq_pool.enqueue_job(
                "run_scan_job",
                scan.id,
                connection.id,
                schedule.sample_size,
                _job_id=f"scan:{scan.id}",
            )

            schedule.last_run_at = now
            schedule.next_run_at = advance_schedule(schedule, now=now)

            enqueued += 1
            logger.info(
                "scheduler.enqueued scan_id=%s schedule_id=%s next_run_at=%s",
                scan.id, schedule.id, schedule.next_run_at,
            )

        # Commit always — the skip-running branch also mutates
        # next_run_at, and an empty commit is a no-op.
        await session.commit()
        return enqueued
