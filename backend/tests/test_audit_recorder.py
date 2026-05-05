"""Tests for app/audit/recorder.py.

Covers:
  - Atomic mode (session passed): event added but caller commits.
  - Standalone mode (no session): opens own session, commits.
  - Never raises: a failure inside the helper is logged, not bubbled.
  - Request-scoped IP / user-agent capture, X-Forwarded-For honored.
  - User-agent truncation at 512 chars.
  - Default empty-dict metadata when None passed.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import uuid6
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy import select

from app.audit.recorder import _client_ip, record_audit
from app.models import AuditEvent, Organization


async def _seed_org(test_engine) -> Organization:
    Session = async_sessionmaker(test_engine, expire_on_commit=False)
    async with Session() as s:
        org = Organization(name=f"audit-{uuid6.uuid7()}")
        s.add(org)
        await s.commit()
        await s.refresh(org)
        s.expunge(org)
        return org


def _fake_request(*, headers=None, client_host="1.2.3.4"):
    """Minimal Request stub for IP / UA capture."""
    request = MagicMock()
    request.headers = {k.lower(): v for k, v in (headers or {}).items()}
    request.client = MagicMock(host=client_host) if client_host else None
    return request


# ---------------------------------------------------------------------------
# Atomic mode
# ---------------------------------------------------------------------------
class TestAtomicMode:
    async def test_atomic_adds_to_session_caller_commits(self, test_engine):
        org = await _seed_org(test_engine)
        Session = async_sessionmaker(test_engine, expire_on_commit=False)

        async with Session() as s:
            await record_audit(
                session=s,
                org_id=org.id,
                event_category="auth",
                event_type="auth.login",
            )
            # Not committed yet — record exists in the in-memory transaction.
            await s.commit()

        async with Session() as s:
            rows = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).all()
            assert len(rows) == 1
            assert rows[0].event_type == "auth.login"


# ---------------------------------------------------------------------------
# Standalone mode
# ---------------------------------------------------------------------------
class TestStandaloneMode:
    async def test_standalone_opens_own_session_and_commits(self, test_engine):
        org = await _seed_org(test_engine)
        await record_audit(
            org_id=org.id,
            event_category="auth",
            event_type="auth.login",
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            rows = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).all()
            assert len(rows) == 1


# ---------------------------------------------------------------------------
# Never raises
# ---------------------------------------------------------------------------
class TestNeverRaises:
    async def test_session_factory_raise_is_swallowed(self, test_engine, monkeypatch):
        """If async_session_factory itself blows up, record_audit logs
        and returns — the audited action is more important than the
        audit row."""
        broken_factory = MagicMock(side_effect=RuntimeError("DB on fire"))
        monkeypatch.setattr(
            "app.db.session.async_session_factory", broken_factory,
        )

        # Must not raise.
        await record_audit(
            org_id=uuid6.uuid7(),
            event_category="auth",
            event_type="auth.login",
        )

    async def test_session_add_raise_is_swallowed(self):
        """If something inside the body raises, record_audit swallows it."""
        broken_session = MagicMock()
        broken_session.add = MagicMock(side_effect=RuntimeError("boom"))
        # Must not raise.
        await record_audit(
            session=broken_session,
            org_id=uuid6.uuid7(),
            event_category="auth",
            event_type="auth.login",
        )


# ---------------------------------------------------------------------------
# Request-scoped fields
# ---------------------------------------------------------------------------
class TestRequestCapture:
    async def test_ip_address_from_request_client(self, test_engine):
        org = await _seed_org(test_engine)
        await record_audit(
            org_id=org.id,
            event_category="auth",
            event_type="auth.login",
            request=_fake_request(client_host="203.0.113.5"),
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            row = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).first()
            # Postgres INET column round-trips as ipaddress.IPv4Address;
            # str() it for comparison.
            assert str(row.ip_address) == "203.0.113.5"

    async def test_x_forwarded_for_leftmost_used(self, test_engine):
        """When behind a proxy chain `client.host` is the proxy; XFF
        carries the real client. Take the leftmost entry."""
        org = await _seed_org(test_engine)
        await record_audit(
            org_id=org.id,
            event_category="auth",
            event_type="auth.login",
            request=_fake_request(
                headers={"X-Forwarded-For": "203.0.113.5, 10.0.0.1, 172.16.0.1"},
                client_host="172.16.0.1",
            ),
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            row = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).first()
            assert str(row.ip_address) == "203.0.113.5"

    async def test_user_agent_captured_and_truncated(self, test_engine):
        org = await _seed_org(test_engine)
        long_ua = "X" * 1000
        await record_audit(
            org_id=org.id,
            event_category="auth",
            event_type="auth.login",
            request=_fake_request(headers={"User-Agent": long_ua}),
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            row = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).first()
            assert row.user_agent is not None
            assert len(row.user_agent) == 512


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
class TestDefaults:
    async def test_metadata_defaults_to_empty_dict(self, test_engine):
        org = await _seed_org(test_engine)
        await record_audit(
            org_id=org.id,
            event_category="auth",
            event_type="auth.login",
            metadata=None,
        )
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            row = (await s.scalars(
                select(AuditEvent).where(AuditEvent.org_id == org.id)
            )).first()
            assert row.metadata_ == {}


# ---------------------------------------------------------------------------
# IP helper unit tests
# ---------------------------------------------------------------------------
class TestClientIp:
    def test_xff_present_returns_leftmost(self):
        req = _fake_request(headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"})
        assert _client_ip(req) == "1.2.3.4"

    def test_no_xff_falls_back_to_client_host(self):
        req = _fake_request(client_host="9.9.9.9")
        assert _client_ip(req) == "9.9.9.9"

    def test_no_client_returns_none(self):
        req = _fake_request(client_host=None)
        # The MagicMock returns None for .client when explicit
        req.client = None
        assert _client_ip(req) is None
