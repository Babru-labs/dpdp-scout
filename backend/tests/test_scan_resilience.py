"""Tests for the heartbeat + janitor primitives that replaced the
original FastAPI-BackgroundTasks scan execution.

What we're proving:
  * The Arq worker bumps heartbeat_at while a scan is running, so the
    janitor can tell live scans from crashed ones.
  * Orchestrator failures populate scan.error_message with a single
    human string the UI surfaces directly (not just the structured
    JSON `errors` log).
  * The janitor flips stale 'running' scans to 'failed' and leaves
    everything else alone.
  * The janitor falls back to started_at when heartbeat_at is null
    (covers the window between enqueue and first heartbeat).

Tests call `_execute_scan` and `mark_stuck_scans_failed` directly
rather than going through arq + Redis (Option C from Prompt 4 spec).
A single integration test using fakeredis covers the round-trip.
"""
from __future__ import annotations

import asyncio
import secrets
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import AWSConnection, Organization, Scan
from app.tasks.janitor import mark_stuck_scans_failed
from app.tasks.scan import _execute_scan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _seed_running_scan(
    test_engine,
    *,
    heartbeat_at: datetime | None = None,
    started_at: datetime | None = None,
    status: str = "running",
) -> uuid.UUID:
    """Insert a scan + its parent org/connection. Returns the scan's id."""
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"scan-resilience-{uuid6.uuid7()}")
        s.add(org)
        await s.flush()
        conn = AWSConnection(
            org_id=org.id,
            role_arn="arn:aws:iam::123456789012:role/Scanner",
            external_id=secrets.token_urlsafe(16),
            region="ap-south-1",
        )
        s.add(conn)
        await s.flush()
        scan = Scan(
            id=uuid6.uuid7(),
            org_id=org.id,
            connection_id=conn.id,
            status=status,
            started_at=started_at or datetime.utcnow(),
            heartbeat_at=heartbeat_at,
            errors=[],
        )
        s.add(scan)
        await s.commit()
        return scan.id


async def _get_scan(test_engine, scan_id: uuid.UUID) -> Scan | None:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        return await s.get(Scan, scan_id)


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------
class TestHeartbeat:
    async def test_heartbeat_updates_during_scan(self, test_engine, monkeypatch):
        """Mock the orchestrator to sleep longer than one heartbeat
        interval. Assert heartbeat_at was bumped at least once."""
        # Tiny intervals so the test takes <1s.
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 0.1)

        scan_id = await _seed_running_scan(test_engine)
        scan_before = await _get_scan(test_engine, scan_id)
        assert scan_before.heartbeat_at is None

        # Fake orchestrator: blocks for 0.4s in a thread (matches the
        # real to_thread call) so the heartbeat loop fires ≥3 times.
        import time as _time

        def _slow_run(scanner, scan_id_str):
            _time.sleep(0.4)
            raise RuntimeError("intentional — we just need the delay")

        with patch("app.tasks.scan.ScanOrchestrator") as MockOrch:
            MockOrch.return_value.run_scan.side_effect = _slow_run
            with patch("app.tasks.scan.AWSScanner.from_connection"):
                await _execute_scan(scan_id, scan_before.connection_id, sample_size=10)

        scan_after = await _get_scan(test_engine, scan_id)
        # Orchestrator raised, so status is failed — but heartbeat fired
        # at least once before the failure landed.
        assert scan_after.status == "failed"
        assert scan_after.heartbeat_at is not None, (
            "Heartbeat loop should have updated heartbeat_at at least once"
        )

    async def test_scan_failure_marks_failed_with_error_message(
        self, test_engine, monkeypatch
    ):
        """Orchestrator raises → scan.status=failed, error_message
        contains the exception, structured `errors` JSON untouched."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        scan_id = await _seed_running_scan(test_engine)
        scan = await _get_scan(test_engine, scan_id)

        with patch("app.tasks.scan.ScanOrchestrator") as MockOrch:
            MockOrch.return_value.run_scan.side_effect = RuntimeError(
                "boto3 ConnectTimeout: AssumeRole timed out after 30s"
            )
            with patch("app.tasks.scan.AWSScanner.from_connection"):
                await _execute_scan(scan_id, scan.connection_id, sample_size=10)

        scan_after = await _get_scan(test_engine, scan_id)
        assert scan_after.status == "failed"
        assert scan_after.completed_at is not None
        assert scan_after.error_message is not None
        assert "ConnectTimeout" in scan_after.error_message

    async def test_failed_connection_marks_scan_failed(
        self, test_engine, monkeypatch
    ):
        """If the connection vanished between enqueue and dequeue, the
        scan job marks the scan failed with a clear message rather than
        crashing the worker."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        scan_id = await _seed_running_scan(test_engine)
        # Pass a connection_id that doesn't exist.
        await _execute_scan(scan_id, uuid6.uuid7(), sample_size=10)

        scan_after = await _get_scan(test_engine, scan_id)
        assert scan_after.status == "failed"
        assert "Connection not found" in scan_after.error_message


# ---------------------------------------------------------------------------
# Janitor
# ---------------------------------------------------------------------------
class TestJanitor:
    async def test_marks_stuck_scan_failed(self, test_engine, monkeypatch):
        """Insert a scan with heartbeat_at older than the timeout; janitor
        flips it to failed with a 'timed out' message."""
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)
        old = datetime.utcnow() - timedelta(seconds=700)
        scan_id = await _seed_running_scan(test_engine, heartbeat_at=old, started_at=old)

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 1

        scan = await _get_scan(test_engine, scan_id)
        assert scan.status == "failed"
        assert scan.completed_at is not None
        assert "timed out" in scan.error_message

    async def test_ignores_recent_heartbeat(self, test_engine, monkeypatch):
        """Scan whose heartbeat is within the timeout window is healthy
        — janitor must not touch it."""
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)
        recent = datetime.utcnow() - timedelta(seconds=60)
        scan_id = await _seed_running_scan(test_engine, heartbeat_at=recent)

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 0

        scan = await _get_scan(test_engine, scan_id)
        assert scan.status == "running"
        assert scan.error_message is None

    async def test_ignores_completed_scans(self, test_engine, monkeypatch):
        """A scan in 'complete' or 'failed' state with very old
        heartbeat_at must not be touched — only 'running' scans are
        candidates for the janitor."""
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)
        old = datetime.utcnow() - timedelta(seconds=10_000)
        scan_id = await _seed_running_scan(
            test_engine, heartbeat_at=old, status="complete"
        )

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 0

        scan = await _get_scan(test_engine, scan_id)
        assert scan.status == "complete"
        assert scan.error_message is None

    async def test_uses_started_at_when_heartbeat_null(
        self, test_engine, monkeypatch
    ):
        """A scan whose worker died before the first heartbeat: heartbeat_at
        is null but started_at is older than the timeout. coalesce() in
        the janitor query must catch it."""
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)
        old = datetime.utcnow() - timedelta(seconds=700)
        scan_id = await _seed_running_scan(
            test_engine, heartbeat_at=None, started_at=old
        )

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 1

        scan = await _get_scan(test_engine, scan_id)
        assert scan.status == "failed"

    async def test_started_recently_no_heartbeat_left_alone(
        self, test_engine, monkeypatch
    ):
        """A scan that just started but hasn't heartbeated yet (within
        the first heartbeat interval) must NOT be flipped — that's the
        normal ramp-up window."""
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)
        recent = datetime.utcnow() - timedelta(seconds=10)
        scan_id = await _seed_running_scan(
            test_engine, heartbeat_at=None, started_at=recent
        )

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 0

        scan = await _get_scan(test_engine, scan_id)
        assert scan.status == "running"


# ---------------------------------------------------------------------------
# Scan model unit
# ---------------------------------------------------------------------------
class TestScanIsStuck:
    """Direct unit tests for Scan.is_stuck() — the pure-Python helper the
    janitor query mirrors."""

    def _scan(self, **kwargs) -> Scan:
        defaults = dict(
            org_id=uuid.uuid4(),
            connection_id=uuid.uuid4(),
            status="running",
            started_at=datetime.utcnow(),
            heartbeat_at=None,
            errors=[],
        )
        defaults.update(kwargs)
        return Scan(**defaults)

    def test_not_running_is_never_stuck(self):
        old = datetime.utcnow() - timedelta(hours=1)
        s = self._scan(status="complete", heartbeat_at=old)
        assert s.is_stuck(timeout_seconds=600) is False

    def test_recent_heartbeat_not_stuck(self):
        recent = datetime.utcnow() - timedelta(seconds=60)
        s = self._scan(heartbeat_at=recent)
        assert s.is_stuck(timeout_seconds=600) is False

    def test_stale_heartbeat_is_stuck(self):
        old = datetime.utcnow() - timedelta(seconds=700)
        s = self._scan(heartbeat_at=old, started_at=old)
        assert s.is_stuck(timeout_seconds=600) is True

    def test_falls_back_to_started_at_when_heartbeat_null(self):
        old = datetime.utcnow() - timedelta(seconds=700)
        s = self._scan(heartbeat_at=None, started_at=old)
        assert s.is_stuck(timeout_seconds=600) is True


# ---------------------------------------------------------------------------
# POST /api/scans now enqueues to Arq
# ---------------------------------------------------------------------------
class TestEnqueue:
    async def test_post_scans_enqueues_arq_job(self, authenticated_client):
        """POST /api/scans should call arq_pool.enqueue_job exactly once
        with the scan_id, connection_id, and sample_size."""
        # Create a connection via the API so it lives in the founder's org.
        create_resp = await authenticated_client.post(
            "/api/connections",
            json={"name": "Enqueue Test Conn", "region": "ap-south-1"},
        )
        assert create_resp.status_code == 201
        connection_id = create_resp.json()["connection_id"]

        from app.api.main import app
        app.state.arq_pool.enqueue_job.reset_mock()

        post_resp = await authenticated_client.post(
            "/api/scans", json={"connection_id": connection_id}
        )
        assert post_resp.status_code == 200
        scan_id = post_resp.json()["scan_id"]

        app.state.arq_pool.enqueue_job.assert_awaited_once()
        args, kwargs = app.state.arq_pool.enqueue_job.call_args
        assert args[0] == "run_scan_job"
        assert str(args[1]) == scan_id
        assert str(args[2]) == connection_id
        assert kwargs["_job_id"] == f"scan:{scan_id}"


# ---------------------------------------------------------------------------
# Worker settings sanity
# ---------------------------------------------------------------------------
class TestWorkerSettings:
    """Catch the most common breakage when bumping arq versions:
    WorkerSettings missing required attributes, wrong function name,
    cron registered without the correct coroutine."""

    def test_worker_settings_registers_run_scan_job(self):
        from app.tasks.worker import WorkerSettings
        names = [f.__name__ for f in WorkerSettings.functions]
        assert "run_scan_job" in names

    def test_worker_settings_registers_janitor_cron(self):
        from app.tasks.worker import WorkerSettings
        cron_names = [c.coroutine.__name__ for c in WorkerSettings.cron_jobs]
        assert "mark_stuck_scans_failed" in cron_names

    def test_worker_settings_max_tries_is_one(self):
        """No silent retries on scan failures — masks real errors."""
        from app.tasks.worker import WorkerSettings
        assert WorkerSettings.max_tries == 1
