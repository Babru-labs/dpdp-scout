"""Tests for app/notifications/dispatch.py.

Strategy:
  * Mock SlackChannel.send + EmailChannel.send via monkeypatch so we
    test the dispatch logic without real HTTP / email.
  * Seed scans + channels + preferences via direct DB inserts (faster
    than going through the API).
  * Call dispatch_for_scan() directly.

The MOST IMPORTANT test in this file is `test_failure_isolation`:
proving one broken channel can't break the rest. Without that
guarantee, a misconfigured Slack URL silently breaks every scan
notification for the org.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import (
    AWSConnection,
    NotificationChannel,
    NotificationPreference,
    Organization,
    Scan,
)
from app.notifications.dispatch import dispatch_for_scan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _seed_org_with_channels(
    test_engine,
    *,
    slack_channels: int = 1,
    email_channels: int = 1,
) -> tuple[Organization, AWSConnection, list[NotificationChannel]]:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"notif-{uuid6.uuid7()}")
        s.add(org)
        await s.flush()
        conn = AWSConnection(
            org_id=org.id,
            name="Acme Prod",
            role_arn="arn:aws:iam::123:role/X",
            external_id=secrets.token_urlsafe(16),
            region="ap-south-1",
        )
        s.add(conn)
        await s.flush()
        channels: list[NotificationChannel] = []
        for i in range(slack_channels):
            ch = NotificationChannel(
                org_id=org.id,
                channel_type="slack",
                name=f"#alerts-{i}",
                config={"webhook_url": f"https://hooks.slack.com/services/T/B/{i}"},
                is_enabled=True,
            )
            s.add(ch)
            channels.append(ch)
        for i in range(email_channels):
            ch = NotificationChannel(
                org_id=org.id,
                channel_type="email",
                name=f"oncall-{i}@example.com",
                config={"to_address": f"oncall-{i}@example.com"},
                is_enabled=True,
            )
            s.add(ch)
            channels.append(ch)
        await s.flush()
        # All-events-enabled defaults
        for ch in channels:
            for et in ("scan.completed", "scan.failed", "compliance.score_changed"):
                s.add(NotificationPreference(
                    channel_id=ch.id, event_type=et,
                    is_enabled=True, config={},
                ))
        await s.commit()
        for o in (org, conn, *channels):
            await s.refresh(o)
            s.expunge(o)
        return org, conn, channels


async def _seed_scan(
    test_engine,
    *,
    org: Organization,
    conn: AWSConnection,
    status: str,
    score: int | None = None,
    grade: str | None = None,
    error_message: str | None = None,
    triggered_by: str = "manual",
    completed_offset_minutes: int = 0,
) -> Scan:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        now = datetime.utcnow()
        scan = Scan(
            id=uuid6.uuid7(),
            org_id=org.id,
            connection_id=conn.id,
            status=status,
            triggered_by=triggered_by,
            started_at=now - timedelta(minutes=1, seconds=completed_offset_minutes * 60),
            completed_at=now - timedelta(minutes=completed_offset_minutes),
            compliance_score=score,
            compliance_grade=grade,
            error_message=error_message,
            errors=[],
        )
        s.add(scan)
        await s.commit()
        await s.refresh(scan)
        s.expunge(scan)
        return scan


@pytest.fixture
def captured_sends(monkeypatch):
    """Patch SlackChannel.send + EmailChannel.send to capture invocations
    instead of doing real I/O. Returns lists keyed by type."""
    sent_slack: list[dict] = []
    sent_email: list[dict] = []

    async def fake_slack_send(self, payload):
        sent_slack.append({"webhook_url": self._webhook_url, "payload": payload})

    async def fake_email_send(self, payload):
        sent_email.append({"to": self._to, "payload": payload})

    monkeypatch.setattr(
        "app.notifications.channels.SlackChannel.send", fake_slack_send,
    )
    monkeypatch.setattr(
        "app.notifications.channels.EmailChannel.send", fake_email_send,
    )
    return {"slack": sent_slack, "email": sent_email}


# ---------------------------------------------------------------------------
# Happy paths
# ---------------------------------------------------------------------------
class TestFanOut:
    async def test_completed_scan_fans_out_to_all_channels(
        self, test_engine, captured_sends,
    ):
        org, conn, _ = await _seed_org_with_channels(test_engine)
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        await dispatch_for_scan(scan.id)

        # 1 Slack + 1 Email both got the scan.completed event
        assert len(captured_sends["slack"]) == 1
        assert len(captured_sends["email"]) == 1
        for sent in captured_sends["slack"] + captured_sends["email"]:
            assert "Acme Prod" in sent["payload"].title
            assert sent["payload"].severity == "info"  # grade B

    async def test_failed_scan_fires_failed_event_only(
        self, test_engine, captured_sends,
    ):
        org, conn, _ = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="failed", error_message="boto3 timed out",
            triggered_by="schedule",
        )
        await dispatch_for_scan(scan.id)

        assert len(captured_sends["slack"]) == 1
        payload = captured_sends["slack"][0]["payload"]
        assert "failed" in payload.title.lower()
        assert "boto3 timed out" in payload.summary
        assert payload.severity == "warning"  # scheduled failure


# ---------------------------------------------------------------------------
# Score-change threshold
# ---------------------------------------------------------------------------
class TestScoreChange:
    async def test_above_default_threshold_fires(
        self, test_engine, captured_sends,
    ):
        org, conn, _ = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        # Previous scan: score=85
        await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
            completed_offset_minutes=60,  # 1 hour ago
        )
        # Current: score=70 → delta 15, default threshold 5 → fires
        current = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=70, grade="C",
        )
        await dispatch_for_scan(current.id)

        # 2 events: scan.completed + score_changed
        assert len(captured_sends["slack"]) == 2
        titles = [s["payload"].title for s in captured_sends["slack"]]
        assert any("Scan completed" in t for t in titles)
        assert any("dropped 15 points" in t for t in titles)

    async def test_below_default_threshold_does_not_fire(
        self, test_engine, captured_sends,
    ):
        org, conn, _ = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
            completed_offset_minutes=60,
        )
        # delta 2 < default threshold 5
        current = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=83, grade="B",
        )
        await dispatch_for_scan(current.id)

        # Only scan.completed; no score_changed
        assert len(captured_sends["slack"]) == 1
        assert "Scan completed" in captured_sends["slack"][0]["payload"].title

    async def test_per_channel_threshold_override(
        self, test_engine, captured_sends,
    ):
        """One channel sets threshold=1 (sensitive), another uses default 5.
        delta=2 → only the sensitive channel gets score_changed."""
        org, conn, channels = await _seed_org_with_channels(
            test_engine, slack_channels=2, email_channels=0,
        )
        # Override the FIRST channel's score_changed threshold to 1
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            pref = await s.scalar(__import__("sqlalchemy").select(NotificationPreference)
                .where(NotificationPreference.channel_id == channels[0].id)
                .where(NotificationPreference.event_type == "compliance.score_changed")
            )
            pref.config = {"threshold": 1}
            await s.commit()

        await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
            completed_offset_minutes=60,
        )
        current = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=83, grade="B",
        )
        await dispatch_for_scan(current.id)

        # Channel 0: scan.completed + score_changed (threshold=1)
        # Channel 1: scan.completed only (default threshold=5)
        # Total: 3 sends
        webhook_urls = [s["webhook_url"] for s in captured_sends["slack"]]
        ch0_url = channels[0].config["webhook_url"]
        ch1_url = channels[1].config["webhook_url"]
        assert webhook_urls.count(ch0_url) == 2
        assert webhook_urls.count(ch1_url) == 1


class TestNoPreviousScan:
    async def test_first_scan_no_score_changed(self, test_engine, captured_sends):
        """First scan ever for a connection: no previous → no score_changed."""
        org, conn, _ = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        await dispatch_for_scan(scan.id)

        assert len(captured_sends["slack"]) == 1
        assert "Scan completed" in captured_sends["slack"][0]["payload"].title


# ---------------------------------------------------------------------------
# Failure isolation — the critical safety property
# ---------------------------------------------------------------------------
class TestFailureIsolation:
    async def test_one_broken_channel_does_not_break_others(
        self, test_engine, monkeypatch,
    ):
        """Slack send raises — Email send must still happen, dispatch
        must not raise."""
        sent_email: list[dict] = []
        slack_attempts = [0]

        async def broken_slack(self, payload):
            slack_attempts[0] += 1
            raise RuntimeError("Slack is down")

        async def fake_email(self, payload):
            sent_email.append({"to": self._to})

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", broken_slack,
        )
        monkeypatch.setattr(
            "app.notifications.channels.EmailChannel.send", fake_email,
        )

        org, conn, _ = await _seed_org_with_channels(test_engine)
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        # Should NOT raise
        await dispatch_for_scan(scan.id)

        assert slack_attempts[0] == 1, "Slack should have been attempted"
        assert len(sent_email) == 1, "Email must still send despite Slack failure"

    async def test_dispatch_never_raises_on_total_breakage(
        self, test_engine, monkeypatch,
    ):
        """Even if EVERYTHING is broken, dispatch returns without raising —
        the worker completes the scan regardless."""
        async def boom(self, payload):
            raise RuntimeError("everything is on fire")

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", boom,
        )
        monkeypatch.setattr(
            "app.notifications.channels.EmailChannel.send", boom,
        )

        org, conn, _ = await _seed_org_with_channels(test_engine)
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        # Must not raise
        await dispatch_for_scan(scan.id)


# ---------------------------------------------------------------------------
# Disabled channel / preference / no channels
# ---------------------------------------------------------------------------
class TestDisabledStates:
    async def test_disabled_channel_not_dispatched(
        self, test_engine, captured_sends,
    ):
        org, conn, channels = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        # Disable the channel
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            ch = await s.get(NotificationChannel, channels[0].id)
            ch.is_enabled = False
            await s.commit()

        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        await dispatch_for_scan(scan.id)
        assert captured_sends["slack"] == []

    async def test_disabled_preference_not_dispatched(
        self, test_engine, captured_sends,
    ):
        org, conn, channels = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            pref = await s.scalar(__import__("sqlalchemy").select(NotificationPreference)
                .where(NotificationPreference.channel_id == channels[0].id)
                .where(NotificationPreference.event_type == "scan.completed")
            )
            pref.is_enabled = False
            await s.commit()

        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="complete", score=85, grade="B",
        )
        await dispatch_for_scan(scan.id)
        assert captured_sends["slack"] == []

    async def test_no_channels_returns_cleanly(
        self, test_engine, captured_sends,
    ):
        # Org without any channels
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = Organization(name="no-channels")
            s.add(org)
            await s.flush()
            conn = AWSConnection(
                org_id=org.id,
                role_arn="arn:aws:iam::123:role/X",
                external_id=secrets.token_urlsafe(16),
                region="ap-south-1",
            )
            s.add(conn)
            await s.flush()  # populate conn.id
            scan = Scan(
                id=uuid6.uuid7(),
                org_id=org.id,
                connection_id=conn.id,
                status="complete",
                triggered_by="manual",
                started_at=datetime.utcnow(),
                completed_at=datetime.utcnow(),
                compliance_score=85,
                compliance_grade="B",
                errors=[],
            )
            s.add(scan)
            await s.commit()
            scan_id = scan.id

        # Should return cleanly, no errors
        await dispatch_for_scan(scan_id)
        assert captured_sends["slack"] == []
        assert captured_sends["email"] == []


# ---------------------------------------------------------------------------
# Non-terminal status
# ---------------------------------------------------------------------------
class TestNonTerminal:
    async def test_running_scan_skipped(self, test_engine, captured_sends):
        """Defensive: dispatch_for_scan called early on a 'running' scan
        should NOT fire any events."""
        org, conn, _ = await _seed_org_with_channels(
            test_engine, slack_channels=1, email_channels=0,
        )
        scan = await _seed_scan(
            test_engine, org=org, conn=conn,
            status="running", score=None, grade=None,
        )
        await dispatch_for_scan(scan.id)
        assert captured_sends["slack"] == []

    async def test_unknown_scan_id_skipped(self, test_engine, captured_sends):
        """A bogus scan_id must not raise."""
        await dispatch_for_scan(uuid6.uuid7())
        assert captured_sends["slack"] == []
