"""Confirms audit hooks fire at every meaningful site.

Strategy: trigger the action via API or directly call the worker
function, then query audit_events for the expected event_type.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import uuid6
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import (
    AuditEvent,
    AWSConnection,
    NotificationChannel,
    NotificationPreference,
    Organization,
    Scan,
    ScanSchedule,
)
from app.tasks.janitor import mark_stuck_scans_failed
from app.tasks.scan import _execute_scan
from app.tasks.scheduler import enqueue_due_scans


async def _fetch_audit(test_engine, **filters) -> list[AuditEvent]:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        stmt = select(AuditEvent)
        for k, v in filters.items():
            stmt = stmt.where(getattr(AuditEvent, k) == v)
        return list((await s.scalars(stmt)).all())


# ---------------------------------------------------------------------------
# Auth — login fires per-membership
# ---------------------------------------------------------------------------
class TestAuthHooks:
    async def test_login_emits_auth_login_per_membership(
        self, authenticated_client, test_engine,
    ):
        # `authenticated_client` already performed a login during setup.
        events = await _fetch_audit(test_engine, event_type="auth.login")
        assert len(events) >= 1
        assert events[0].actor_user_id is not None
        assert events[0].metadata_.get("email") == "founder@example.com"


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------
class TestConnectionHooks:
    async def test_create_connection_emits_audit(
        self, authenticated_client, test_engine,
    ):
        resp = await authenticated_client.post(
            "/api/connections",
            json={"name": "Audit Test", "region": "ap-south-1"},
        )
        assert resp.status_code == 201
        cid = uuid.UUID(resp.json()["connection_id"])

        events = await _fetch_audit(
            test_engine, event_type="connection.created", resource_id=cid,
        )
        assert len(events) == 1
        assert events[0].metadata_.get("name") == "Audit Test"
        assert events[0].metadata_.get("region") == "ap-south-1"

    async def test_delete_connection_emits_audit(
        self, authenticated_client, test_engine,
    ):
        create = await authenticated_client.post(
            "/api/connections",
            json={"name": "To Delete", "region": "ap-south-1"},
        )
        cid = uuid.UUID(create.json()["connection_id"])
        del_resp = await authenticated_client.delete(f"/api/connections/{cid}")
        assert del_resp.status_code == 204

        events = await _fetch_audit(
            test_engine, event_type="connection.deleted", resource_id=cid,
        )
        assert len(events) == 1


# ---------------------------------------------------------------------------
# Scans — manual trigger + worker terminal + janitor
# ---------------------------------------------------------------------------
class TestScanHooks:
    async def test_manual_scan_trigger_emits_audit_with_user(
        self, authenticated_client, test_engine,
    ):
        # Set up a verified connection.
        create = await authenticated_client.post(
            "/api/connections",
            json={"name": "Scan Hook", "region": "ap-south-1"},
        )
        cid = uuid.UUID(create.json()["connection_id"])
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            conn = await s.get(AWSConnection, cid)
            conn.role_arn = "arn:aws:iam::123:role/Test"
            conn.verified_at = datetime.utcnow()
            await s.commit()

        post = await authenticated_client.post(
            "/api/scans", json={"connection_id": str(cid)},
        )
        scan_id = uuid.UUID(post.json()["scan_id"])

        events = await _fetch_audit(
            test_engine, event_type="scan.triggered", resource_id=scan_id,
        )
        assert len(events) == 1
        assert events[0].metadata_.get("triggered_by") == "manual"
        assert events[0].actor_user_id is not None  # the founder

    async def test_worker_failed_scan_emits_audit_as_system(
        self, test_engine, monkeypatch,
    ):
        """Orchestrator raises → _mark_failed → scan.failed audit
        with actor_label='system:worker'."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = Organization(name=f"hook-{uuid6.uuid7()}")
            s.add(org)
            await s.flush()
            conn = AWSConnection(
                org_id=org.id,
                role_arn="arn:aws:iam::123:role/X",
                external_id=secrets.token_urlsafe(16),
                region="ap-south-1",
            )
            s.add(conn)
            await s.flush()
            scan = Scan(
                id=uuid6.uuid7(),
                org_id=org.id,
                connection_id=conn.id,
                status="running",
                triggered_by="manual",
                started_at=datetime.utcnow(),
                errors=[],
            )
            s.add(scan)
            await s.commit()
            scan_id = scan.id
            conn_id = conn.id

        with patch("app.tasks.scan.ScanOrchestrator") as MockOrch:
            MockOrch.return_value.run_scan.side_effect = RuntimeError("boom")
            with patch("app.tasks.scan.AWSScanner.from_connection"):
                # Patch dispatch so it doesn't try real notifications
                with patch(
                    "app.notifications.dispatch.dispatch_for_scan",
                    AsyncMock(),
                ):
                    await _execute_scan(scan_id, conn_id, sample_size=10)

        events = await _fetch_audit(
            test_engine, event_type="scan.failed", resource_id=scan_id,
        )
        assert len(events) == 1
        assert events[0].actor_user_id is None
        assert events[0].actor_label == "system:worker"

    async def test_janitor_emits_scan_timed_out(self, test_engine, monkeypatch):
        monkeypatch.setattr(settings, "scan_timeout_seconds", 600)

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = Organization(name=f"janitor-{uuid6.uuid7()}")
            s.add(org)
            await s.flush()
            conn = AWSConnection(
                org_id=org.id,
                role_arn="arn:aws:iam::123:role/X",
                external_id=secrets.token_urlsafe(16),
                region="ap-south-1",
            )
            s.add(conn)
            await s.flush()
            old = datetime.utcnow() - timedelta(seconds=700)
            scan = Scan(
                id=uuid6.uuid7(),
                org_id=org.id,
                connection_id=conn.id,
                status="running",
                triggered_by="manual",
                started_at=old,
                heartbeat_at=old,
                errors=[],
            )
            s.add(scan)
            await s.commit()
            scan_id = scan.id

        count = await mark_stuck_scans_failed(ctx=None)
        assert count == 1

        events = await _fetch_audit(
            test_engine, event_type="scan.timed_out", resource_id=scan_id,
        )
        assert len(events) == 1
        assert events[0].actor_label == "system:janitor"


# ---------------------------------------------------------------------------
# Scheduler emits scan.triggered with system:scheduler actor
# ---------------------------------------------------------------------------
class TestSchedulerHooks:
    async def test_scheduler_emits_scan_triggered_as_scheduler(
        self, test_engine,
    ):
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = Organization(name=f"sched-{uuid6.uuid7()}")
            s.add(org)
            await s.flush()
            conn = AWSConnection(
                org_id=org.id,
                role_arn="arn:aws:iam::123:role/X",
                external_id=secrets.token_urlsafe(16),
                region="ap-south-1",
            )
            s.add(conn)
            await s.flush()
            sched = ScanSchedule(
                org_id=org.id,
                connection_id=conn.id,
                cadence="daily",
                hour_utc=2,
                sample_size=20,
                paused=False,
                next_run_at=datetime.utcnow() - timedelta(minutes=5),
            )
            s.add(sched)
            await s.commit()

        ctx = {"redis": AsyncMock()}
        count = await enqueue_due_scans(ctx)
        assert count == 1

        events = await _fetch_audit(test_engine, event_type="scan.triggered")
        # Should be exactly the scheduler-fired one
        scheduler_events = [e for e in events if e.actor_label == "system:scheduler"]
        assert len(scheduler_events) == 1
        assert scheduler_events[0].metadata_.get("triggered_by") == "schedule"


# ---------------------------------------------------------------------------
# Notification channels — webhook URL masked
# ---------------------------------------------------------------------------
class TestChannelHooks:
    async def test_create_channel_emits_audit_with_masked_webhook(
        self, authenticated_client, test_engine,
    ):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#audit-test",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/SECRET-TOKEN"},
            },
        )
        assert resp.status_code == 201
        cid = uuid.UUID(resp.json()["id"])

        events = await _fetch_audit(
            test_engine, event_type="channel.created", resource_id=cid,
        )
        assert len(events) == 1
        # Webhook URL must NOT appear in audit metadata — secret-leak guard
        meta_str = str(events[0].metadata_)
        assert "SECRET-TOKEN" not in meta_str
        assert events[0].metadata_["config"]["webhook_url"] == "<redacted>"

    async def test_test_channel_emits_audit_with_success(
        self, authenticated_client, test_engine, monkeypatch,
    ):
        async def noop(self, payload):
            return None
        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", noop,
        )

        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#x",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/x"},
            },
        )
        cid = uuid.UUID(c.json()["id"])
        await authenticated_client.post(f"/api/notifications/channels/{cid}/test")

        events = await _fetch_audit(
            test_engine, event_type="channel.test_sent", resource_id=cid,
        )
        assert len(events) == 1
        assert events[0].metadata_.get("success") is True
