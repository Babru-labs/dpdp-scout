"""Integration tests for the Arq scheduler cron (app/tasks/scheduler.py).

We call enqueue_due_scans() directly with a hand-built ctx that has a
mocked enqueue_job — same pattern as test_scan_resilience.py. This
proves the scheduler picks the right schedules, marks scans correctly,
and advances next_run_at.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import AWSConnection, Organization, Scan, ScanSchedule
from app.tasks.scheduler import enqueue_due_scans


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _seed_org_connection_schedule(
    test_engine,
    *,
    next_run_at: datetime,
    paused: bool = False,
    role_arn: str | None = "arn:aws:iam::123456789012:role/Test",
    cadence: str = "daily",
    hour_utc: int = 2,
    day_of_week: int | None = None,
    day_of_month: int | None = None,
) -> tuple[AWSConnection, ScanSchedule]:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"sched-{uuid6.uuid7()}")
        s.add(org)
        await s.flush()
        conn = AWSConnection(
            org_id=org.id,
            role_arn=role_arn,
            external_id=secrets.token_urlsafe(16),
            region="ap-south-1",
        )
        s.add(conn)
        await s.flush()
        sched = ScanSchedule(
            org_id=org.id,
            connection_id=conn.id,
            cadence=cadence,
            hour_utc=hour_utc,
            day_of_week=day_of_week,
            day_of_month=day_of_month,
            sample_size=20,
            paused=paused,
            next_run_at=next_run_at,
        )
        s.add(sched)
        await s.commit()
        await s.refresh(conn)
        await s.refresh(sched)
        s.expunge(conn)
        s.expunge(sched)
        return conn, sched


async def _get_schedule(test_engine, schedule_id) -> ScanSchedule:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        return await s.get(ScanSchedule, schedule_id)


def _ctx() -> dict:
    """Hand-built arq ctx with a mocked enqueue_job."""
    return {"redis": AsyncMock()}


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------
class TestEnqueueDueScans:
    async def test_due_schedule_creates_scan_and_advances(self, test_engine):
        past = datetime.utcnow() - timedelta(minutes=5)
        conn, sched = await _seed_org_connection_schedule(test_engine, next_run_at=past)
        ctx = _ctx()

        count = await enqueue_due_scans(ctx)
        assert count == 1
        ctx["redis"].enqueue_job.assert_awaited_once()

        # Assert enqueue payload
        args, kwargs = ctx["redis"].enqueue_job.call_args
        assert args[0] == "run_scan_job"
        assert args[2] == conn.id  # connection_id
        assert kwargs["_job_id"].startswith("scan:")

        # Schedule advanced + last_run_at populated
        sched_after = await _get_schedule(test_engine, sched.id)
        assert sched_after.last_run_at is not None
        assert sched_after.next_run_at > datetime.utcnow()

        # Scan row exists with triggered_by='schedule'
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scans = (await s.scalars(
                __import__("sqlalchemy").select(Scan).where(Scan.connection_id == conn.id)
            )).all()
            assert len(scans) == 1
            assert scans[0].triggered_by == "schedule"
            assert scans[0].status == "running"


class TestSkippedSchedules:
    async def test_paused_schedule_is_not_fired(self, test_engine):
        past = datetime.utcnow() - timedelta(minutes=5)
        _, sched = await _seed_org_connection_schedule(
            test_engine, next_run_at=past, paused=True,
        )
        ctx = _ctx()
        count = await enqueue_due_scans(ctx)
        assert count == 0
        ctx["redis"].enqueue_job.assert_not_awaited()

        # next_run_at should NOT have been touched on a paused schedule
        sched_after = await _get_schedule(test_engine, sched.id)
        assert sched_after.next_run_at == past
        assert sched_after.last_run_at is None

    async def test_unverified_connection_skipped(self, test_engine):
        past = datetime.utcnow() - timedelta(minutes=5)
        _, sched = await _seed_org_connection_schedule(
            test_engine, next_run_at=past, role_arn=None,
        )
        ctx = _ctx()
        count = await enqueue_due_scans(ctx)
        assert count == 0
        ctx["redis"].enqueue_job.assert_not_awaited()

    async def test_running_scan_blocks_but_advances_schedule(self, test_engine):
        """If a scan is already running for this connection, the scheduler
        skips enqueueing but DOES advance next_run_at — otherwise we'd
        re-evaluate the same row every minute forever."""
        past = datetime.utcnow() - timedelta(minutes=5)
        conn, sched = await _seed_org_connection_schedule(test_engine, next_run_at=past)

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = Scan(
                org_id=conn.org_id,
                connection_id=conn.id,
                status="running",
                started_at=datetime.utcnow(),
                triggered_by="manual",
                errors=[],
            )
            s.add(scan)
            await s.commit()

        ctx = _ctx()
        count = await enqueue_due_scans(ctx)
        assert count == 0
        ctx["redis"].enqueue_job.assert_not_awaited()

        sched_after = await _get_schedule(test_engine, sched.id)
        # Advanced past now because we don't want to retry every minute
        assert sched_after.next_run_at > datetime.utcnow()


class TestFutureSchedule:
    async def test_future_schedule_not_fired(self, test_engine):
        future = datetime.utcnow() + timedelta(hours=1)
        _, sched = await _seed_org_connection_schedule(test_engine, next_run_at=future)
        ctx = _ctx()
        count = await enqueue_due_scans(ctx)
        assert count == 0
        ctx["redis"].enqueue_job.assert_not_awaited()

        sched_after = await _get_schedule(test_engine, sched.id)
        assert sched_after.next_run_at == future
        assert sched_after.last_run_at is None


class TestMissedRunsSkipped:
    async def test_old_next_run_advances_to_future_not_backfill(self, test_engine):
        """A schedule with next_run_at = 3 days ago fires ONCE and advances
        to the next FUTURE occurrence — we don't backfill."""
        three_days_ago = datetime.utcnow() - timedelta(days=3)
        _, sched = await _seed_org_connection_schedule(
            test_engine, next_run_at=three_days_ago,
        )
        ctx = _ctx()
        count = await enqueue_due_scans(ctx)
        assert count == 1  # exactly one scan, not three

        sched_after = await _get_schedule(test_engine, sched.id)
        # Next run is in the future, not yesterday or today's missed slot
        assert sched_after.next_run_at > datetime.utcnow()


class TestNoCtxRedis:
    async def test_no_arq_pool_returns_zero(self, test_engine):
        """If ctx is missing the redis pool (misconfig), don't crash —
        log + return 0. Tests a safety net."""
        past = datetime.utcnow() - timedelta(minutes=5)
        _, _ = await _seed_org_connection_schedule(test_engine, next_run_at=past)
        count = await enqueue_due_scans({})
        assert count == 0
