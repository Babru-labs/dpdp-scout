"""Tests for POST /api/users/me/resource-access-check.

Used by the smart-404 frontend flow: when a resource lookup 404s in
the active workspace, the frontend asks "do I have access to this in
ANY of my orgs?" and offers a one-click switch.

Privacy contract: only orgs the user is already a member of are
probed; the endpoint never reveals existence of resources in orgs
the user has no relationship with.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import (
    AWSConnection,
    Invite,
    InviteStatus,
    Membership,
    NotificationChannel,
    Scan,
    ScanSchedule,
    ScheduleCadence,
)
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
)


PATH = "/api/users/me/resource-access-check"


# ---------------------------------------------------------------------------
# Fixture: a user (carol) who is a member of TWO orgs (alpha, beta) plus
# a separate user (dan) who has no membership in either. Each org has
# one of every resource type so we can probe each independently.
# ---------------------------------------------------------------------------
@pytest.fixture
async def cross_org_world(setup_database):
    engine = _make_engine()
    Session = _make_session(engine)

    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session
    app.state.aws_account_id = "123456789012"

    async def override_get_db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = override_get_db

    # Carol: starts in her own "Carol Org", then we add Alpha + Beta
    # memberships below so she's a member of three orgs total.
    user_carol, _, _ = await _create_user_and_membership(
        Session, email="carol@example.com", password="carol-pass-9999",
        org_name="Carol Org", role="admin", name="Carol",
    )
    user_dan, dan_org, _ = await _create_user_and_membership(
        Session, email="dan@example.com", password="dan-pass-9999",
        org_name="Dan Org", role="admin", name="Dan",
    )

    # Alpha + Beta + their resources
    from app.models import Organization
    async with Session() as s:
        org_alpha = Organization(name="Alpha Org")
        org_beta = Organization(name="Beta Org")
        s.add_all([org_alpha, org_beta])
        await s.flush()

        # Carol joins Alpha and Beta as admin
        s.add(Membership(user_id=user_carol.id, org_id=org_alpha.id, role="admin"))
        s.add(Membership(user_id=user_carol.id, org_id=org_beta.id,  role="admin"))

        # Resources in alpha
        conn_alpha = AWSConnection(
            org_id=org_alpha.id, name="Alpha Conn",
            external_id=secrets.token_urlsafe(32), region="ap-south-1",
        )
        s.add(conn_alpha)
        await s.flush()
        scan_alpha = Scan(
            org_id=org_alpha.id, connection_id=conn_alpha.id,
            status="complete", started_at=datetime.utcnow(),
            errors=[],
        )
        sched_alpha = ScanSchedule(
            org_id=org_alpha.id, connection_id=conn_alpha.id,
            cadence=ScheduleCadence.WEEKLY,
            paused=False,
            next_run_at=datetime.utcnow(),
        )
        ch_alpha = NotificationChannel(
            org_id=org_alpha.id, channel_type="slack",
            name="Alpha Slack", config={"webhook_url": "https://hooks.slack.com/services/T/B/X"},
        )
        invite_alpha = Invite(
            org_id=org_alpha.id, email="newhire@example.com",
            role="member", token_hash="x" * 64,
            invited_by=user_carol.id,
            expires_at=datetime.utcnow(),
        )
        s.add_all([scan_alpha, sched_alpha, ch_alpha, invite_alpha])
        await s.commit()

        for obj in (org_alpha, org_beta, conn_alpha, scan_alpha,
                    sched_alpha, ch_alpha, invite_alpha):
            await s.refresh(obj)
            s.expunge(obj)

    transport = ASGITransport(app=app)

    async def _login(email: str, password: str) -> AsyncClient:
        c = AsyncClient(transport=transport, base_url="http://test")
        login = await c.post(
            "/api/auth/login", data={"username": email, "password": password}
        )
        assert login.status_code == 204
        return c

    client_carol = await _login("carol@example.com", "carol-pass-9999")
    client_dan = await _login("dan@example.com", "dan-pass-9999")

    yield {
        "client_carol": client_carol, "client_dan": client_dan,
        "org_alpha": org_alpha, "org_beta": org_beta,
        "dan_org": dan_org,
        "conn_alpha": conn_alpha, "scan_alpha": scan_alpha,
        "sched_alpha": sched_alpha, "ch_alpha": ch_alpha,
        "invite_alpha": invite_alpha,
        "user_carol": user_carol,
    }

    await client_carol.aclose()
    await client_dan.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    from tests.conftest import _truncate_all
    await _truncate_all()


# ---------------------------------------------------------------------------
# Auth + validation
# ---------------------------------------------------------------------------
class TestAuthAndValidation:
    async def test_unauthenticated_returns_401(self, client):
        r = await client.post(PATH, json={
            "resource_type": "connection",
            "resource_id": str(uuid.uuid4()),
        })
        assert r.status_code == 401

    async def test_invalid_resource_type_returns_422(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "user",  # not in the allowed Literal
            "resource_id": str(uuid.uuid4()),
        })
        assert r.status_code == 422

    async def test_invalid_resource_id_returns_422(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "connection",
            "resource_id": "not-a-uuid",
        })
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# Happy path: Carol probes resources in orgs she's a member of
# ---------------------------------------------------------------------------
class TestResourceFoundInUsersOwnOrg:
    async def test_connection_in_alpha_returns_alpha(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "connection",
            "resource_id": str(cross_org_world["conn_alpha"].id),
        })
        assert r.status_code == 200
        body = r.json()
        assert body["accessible"] is True
        assert body["org_id"] == str(cross_org_world["org_alpha"].id)
        assert body["org_name"] == "Alpha Org"
        assert body["role"] == "admin"

    async def test_scan_in_alpha_returns_alpha(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "scan",
            "resource_id": str(cross_org_world["scan_alpha"].id),
        })
        assert r.status_code == 200
        body = r.json()
        assert body["accessible"] is True
        assert body["org_id"] == str(cross_org_world["org_alpha"].id)

    async def test_schedule_in_alpha_returns_alpha(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "schedule",
            "resource_id": str(cross_org_world["sched_alpha"].id),
        })
        assert r.status_code == 200
        assert r.json()["accessible"] is True

    async def test_channel_in_alpha_returns_alpha(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "channel",
            "resource_id": str(cross_org_world["ch_alpha"].id),
        })
        assert r.status_code == 200
        assert r.json()["accessible"] is True

    async def test_invite_in_alpha_returns_alpha(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "invite",
            "resource_id": str(cross_org_world["invite_alpha"].id),
        })
        assert r.status_code == 200
        body = r.json()
        assert body["accessible"] is True
        assert body["org_id"] == str(cross_org_world["org_alpha"].id)


# ---------------------------------------------------------------------------
# The point of the feature: smart-404 across orgs
# ---------------------------------------------------------------------------
class TestSmartCrossOrg404:
    async def test_dan_cannot_find_alpha_connection(self, cross_org_world):
        """Dan is NOT a member of Alpha. The connection genuinely exists,
        but Dan can't see it — endpoint returns accessible=False so the
        frontend renders a generic not-found message (no "switch to Alpha"
        offer that would leak existence)."""
        r = await cross_org_world["client_dan"].post(PATH, json={
            "resource_type": "connection",
            "resource_id": str(cross_org_world["conn_alpha"].id),
        })
        assert r.status_code == 200
        body = r.json()
        assert body["accessible"] is False
        assert body["org_id"] is None

    async def test_nonexistent_resource_returns_not_accessible(self, cross_org_world):
        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "connection",
            "resource_id": str(uuid.uuid4()),  # never existed
        })
        assert r.status_code == 200
        body = r.json()
        assert body["accessible"] is False
        assert body["org_id"] is None


# ---------------------------------------------------------------------------
# Soft-delete: a resource that was deleted should report not-accessible
# ---------------------------------------------------------------------------
class TestSoftDelete:
    async def test_soft_deleted_connection_returns_not_accessible(self, cross_org_world):
        # Soft-delete the alpha connection
        engine = _make_engine()
        Session = _make_session(engine)
        async with Session() as s:
            from sqlalchemy import update
            await s.execute(
                update(AWSConnection)
                .where(AWSConnection.id == cross_org_world["conn_alpha"].id)
                .values(deleted_at=datetime.utcnow())
            )
            await s.commit()
        await engine.dispose()

        r = await cross_org_world["client_carol"].post(PATH, json={
            "resource_type": "connection",
            "resource_id": str(cross_org_world["conn_alpha"].id),
        })
        assert r.status_code == 200
        assert r.json()["accessible"] is False
