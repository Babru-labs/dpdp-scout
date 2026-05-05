"""End-to-end integration: _execute_scan → terminal commit → dispatch.

Proves the worker hook fires dispatch_for_scan once per scan
invocation, and only on successful terminal transition (not on the
"already terminal" idempotency-guard return path).
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import AWSConnection, Organization, Scan
from app.tasks.scan import _execute_scan


async def _seed_running_scan(test_engine, *, status="running") -> tuple:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"int-{uuid6.uuid7()}")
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
            status=status,
            triggered_by="manual",
            started_at=datetime.utcnow(),
            errors=[],
        )
        s.add(scan)
        await s.commit()
        return org.id, conn.id, scan.id


class TestDispatchHook:
    async def test_dispatch_called_after_orchestrator_failure(
        self, test_engine, monkeypatch,
    ):
        """Orchestrator raises → scan marked failed → dispatch invoked
        with the scan_id."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        org_id, conn_id, scan_id = await _seed_running_scan(test_engine)

        dispatch_calls: list = []

        async def fake_dispatch(sid):
            dispatch_calls.append(sid)

        with patch("app.tasks.scan.ScanOrchestrator") as MockOrch:
            MockOrch.return_value.run_scan.side_effect = RuntimeError("boom")
            with patch("app.tasks.scan.AWSScanner.from_connection"):
                with patch(
                    "app.notifications.dispatch.dispatch_for_scan",
                    fake_dispatch,
                ):
                    await _execute_scan(scan_id, conn_id, sample_size=10)

        assert dispatch_calls == [scan_id]

    async def test_dispatch_NOT_called_when_already_terminal(
        self, test_engine, monkeypatch,
    ):
        """If the scan is already terminal when the worker picks up
        the job (janitor flipped it, or duplicate enqueue), dispatch
        must NOT fire — would double-notify the customer."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        org_id, conn_id, scan_id = await _seed_running_scan(
            test_engine, status="failed",
        )
        dispatch_calls: list = []

        async def fake_dispatch(sid):
            dispatch_calls.append(sid)

        with patch(
            "app.notifications.dispatch.dispatch_for_scan", fake_dispatch,
        ):
            await _execute_scan(scan_id, conn_id, sample_size=10)

        assert dispatch_calls == []

    async def test_dispatch_called_when_connection_missing(
        self, test_engine, monkeypatch,
    ):
        """connection_id points nowhere → _mark_failed → dispatch fires."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        org_id, _, scan_id = await _seed_running_scan(test_engine)

        dispatch_calls: list = []

        async def fake_dispatch(sid):
            dispatch_calls.append(sid)

        with patch(
            "app.notifications.dispatch.dispatch_for_scan", fake_dispatch,
        ):
            await _execute_scan(scan_id, uuid6.uuid7(), sample_size=10)

        assert dispatch_calls == [scan_id]

    async def test_dispatch_failure_does_not_break_scan(
        self, test_engine, monkeypatch,
    ):
        """If dispatch_for_scan raises, the scan record is still
        terminal — the safety net inside dispatch_for_scan + the
        local-import + finally placement together guarantee this."""
        monkeypatch.setattr(settings, "scan_heartbeat_interval_seconds", 60)
        org_id, conn_id, scan_id = await _seed_running_scan(test_engine)

        async def boom(sid):
            raise RuntimeError("dispatch is broken")

        with patch("app.tasks.scan.ScanOrchestrator") as MockOrch:
            MockOrch.return_value.run_scan.side_effect = RuntimeError("scan failed")
            with patch("app.tasks.scan.AWSScanner.from_connection"):
                # Patch the *target* of the local import inside _execute_scan
                with patch(
                    "app.notifications.dispatch.dispatch_for_scan", boom,
                ):
                    # Must not raise
                    await _execute_scan(scan_id, conn_id, sample_size=10)

        # Scan must still be in failed state
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = await s.get(Scan, scan_id)
            assert scan.status == "failed"
