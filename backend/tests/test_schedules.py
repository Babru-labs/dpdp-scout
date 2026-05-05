"""API tests for /api/connections/{id}/schedule.

Coverage:
  * CRUD: GET/POST/PATCH/DELETE plus pause/resume convenience routes
  * Validation: cadence/day-field combos via 422
  * Pre-conditions: schedule rejected on unverified connection
  * Replace semantics: POST when one exists soft-deletes the old
  * Tenant isolation: cross-org probe returns 404
  * RBAC: viewer can read; only admin can write
  * connection-detail response includes schedule shape
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta

import pytest
import uuid6
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import AWSConnection, Membership, ScanSchedule
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
    _truncate_all,
)


# ---------------------------------------------------------------------------
# Helper to create a verified connection in the founder's org
# ---------------------------------------------------------------------------
async def _make_verified_connection(authenticated_client) -> str:
    create_resp = await authenticated_client.post(
        "/api/connections",
        json={"name": "Sched Test Conn", "region": "ap-south-1"},
    )
    assert create_resp.status_code == 201
    cid = create_resp.json()["connection_id"]

    # Mark verified directly via DB — verify endpoint hits real STS.
    Session = async_sessionmaker(_make_engine(), expire_on_commit=False)
    async with Session() as s:
        conn = await s.get(AWSConnection, uuid.UUID(cid))
        conn.role_arn = "arn:aws:iam::123456789012:role/Test"
        conn.verified_at = datetime.utcnow()
        await s.commit()
    return cid


# ---------------------------------------------------------------------------
# CRUD happy paths
# ---------------------------------------------------------------------------
class TestCreate:
    async def test_create_daily_schedule(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 3, "sample_size": 50},
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["cadence"] == "daily"
        assert data["hour_utc"] == 3
        assert data["sample_size"] == 50
        assert data["paused"] is False
        assert data["last_run_at"] is None
        assert data["next_run_at"] is not None

    async def test_create_weekly_schedule(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "weekly", "hour_utc": 9, "day_of_week": 0},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["day_of_week"] == 0

    async def test_create_monthly_schedule(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "monthly", "hour_utc": 2, "day_of_month": 15},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["day_of_month"] == 15

    async def test_replace_existing_schedule_soft_deletes_old(
        self, authenticated_client, test_engine,
    ):
        cid = await _make_verified_connection(authenticated_client)
        first = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 1},
        )
        first_id = first.json()["id"]

        second = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "weekly", "hour_utc": 9, "day_of_week": 2},
        )
        assert second.status_code == 201, second.text
        assert second.json()["id"] != first_id

        # Old row should be soft-deleted
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            old = await s.get(ScanSchedule, uuid.UUID(first_id))
            assert old.deleted_at is not None


class TestValidation:
    async def test_weekly_missing_day_of_week_returns_422(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "weekly", "hour_utc": 9},
        )
        assert resp.status_code == 422

    async def test_daily_with_day_of_week_returns_422(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 9, "day_of_week": 0},
        )
        assert resp.status_code == 422

    async def test_day_of_month_29_rejected(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "monthly", "hour_utc": 2, "day_of_month": 29},
        )
        assert resp.status_code == 422


class TestUnverifiedConnection:
    async def test_unverified_connection_rejected_with_400(self, authenticated_client):
        # Create connection but don't verify (no role_arn)
        create = await authenticated_client.post(
            "/api/connections", json={"name": "Unverified", "region": "ap-south-1"},
        )
        cid = create.json()["connection_id"]

        resp = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        assert resp.status_code == 400
        assert "unverified" in resp.json()["detail"].lower()


class TestGetSchedule:
    async def test_get_when_none_returns_404(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        resp = await authenticated_client.get(f"/api/connections/{cid}/schedule")
        assert resp.status_code == 404

    async def test_get_returns_schedule(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 3},
        )
        resp = await authenticated_client.get(f"/api/connections/{cid}/schedule")
        assert resp.status_code == 200
        assert resp.json()["cadence"] == "daily"


class TestPatch:
    async def test_pause_via_patch(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        resp = await authenticated_client.patch(
            f"/api/connections/{cid}/schedule",
            json={"paused": True},
        )
        assert resp.status_code == 200
        assert resp.json()["paused"] is True

    async def test_change_cadence_recomputes_next_run(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        first = await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        first_next = first.json()["next_run_at"]

        # Change to monthly — next_run_at should be far in the future
        resp = await authenticated_client.patch(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "monthly", "day_of_month": 1},
        )
        assert resp.status_code == 200
        assert resp.json()["next_run_at"] != first_next

    async def test_invalid_cadence_combo_after_patch_rejected(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "weekly", "hour_utc": 2, "day_of_week": 0},
        )
        # Switch cadence to daily WITHOUT clearing day_of_week — bad combo
        resp = await authenticated_client.patch(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily"},
        )
        assert resp.status_code == 422


class TestDelete:
    async def test_delete_soft_deletes(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        resp = await authenticated_client.delete(f"/api/connections/{cid}/schedule")
        assert resp.status_code == 204

        get_after = await authenticated_client.get(f"/api/connections/{cid}/schedule")
        assert get_after.status_code == 404


class TestPauseResumeRoutes:
    async def test_pause_then_resume(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        p = await authenticated_client.post(f"/api/connections/{cid}/schedule/pause")
        assert p.status_code == 200
        assert p.json()["paused"] is True

        r = await authenticated_client.post(f"/api/connections/{cid}/schedule/resume")
        assert r.status_code == 200
        assert r.json()["paused"] is False


# ---------------------------------------------------------------------------
# Connection-detail integration
# ---------------------------------------------------------------------------
class TestConnectionDetailWithSchedule:
    async def test_detail_includes_schedule(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        detail = await authenticated_client.get(f"/api/connections/{cid}")
        assert detail.status_code == 200
        sched = detail.json()["schedule"]
        assert sched is not None
        assert sched["cadence"] == "daily"

    async def test_detail_schedule_null_when_none(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        detail = await authenticated_client.get(f"/api/connections/{cid}")
        assert detail.json()["schedule"] is None

    async def test_list_includes_schedule_summary(self, authenticated_client):
        cid = await _make_verified_connection(authenticated_client)
        await authenticated_client.post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "weekly", "hour_utc": 9, "day_of_week": 0},
        )
        listing = await authenticated_client.get("/api/connections")
        match = next(c for c in listing.json() if c["connection_id"] == cid)
        assert match["schedule_summary"] == {"cadence": "weekly", "paused": False}


# ---------------------------------------------------------------------------
# Tenant isolation + RBAC — separate fixture with two orgs / three roles
# ---------------------------------------------------------------------------
@pytest.fixture
async def schedule_role_world(setup_database):
    """Two orgs (A + B). Org A has admin/member/viewer + a verified
    connection + an existing schedule. Org B has its own admin + a
    verified connection (no schedule)."""
    engine = _make_engine()
    Session = _make_session(engine)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session
    app.state.aws_account_id = "123456789012"

    from unittest.mock import AsyncMock
    app.state.arq_pool = AsyncMock()

    async def override_get_db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = override_get_db

    admin_user, org_a, _ = await _create_user_and_membership(
        Session, email="sched-admin@example.com", password="pass-9999",
        org_name="Sched Org A", role="admin",
    )
    member_user, _, _ = await _create_user_and_membership(
        Session, email="sched-member@example.com", password="pass-9999",
        org_name="Member Personal", role="admin",
    )
    viewer_user, _, _ = await _create_user_and_membership(
        Session, email="sched-viewer@example.com", password="pass-9999",
        org_name="Viewer Personal", role="admin",
    )
    user_b, org_b, _ = await _create_user_and_membership(
        Session, email="sched-other@example.com", password="pass-9999",
        org_name="Sched Org B", role="admin",
    )

    async with Session() as s:
        s.add(Membership(user_id=member_user.id, org_id=org_a.id, role="member"))
        s.add(Membership(user_id=viewer_user.id, org_id=org_a.id, role="viewer"))
        conn_a = AWSConnection(
            org_id=org_a.id, name="A's conn",
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
            role_arn="arn:aws:iam::123:role/A",
            verified_at=datetime.utcnow(),
        )
        conn_b = AWSConnection(
            org_id=org_b.id, name="B's conn",
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
            role_arn="arn:aws:iam::123:role/B",
            verified_at=datetime.utcnow(),
        )
        s.add_all([conn_a, conn_b])
        await s.flush()
        sched_a = ScanSchedule(
            org_id=org_a.id,
            connection_id=conn_a.id,
            cadence="daily",
            hour_utc=2,
            sample_size=20,
            paused=False,
            next_run_at=datetime.utcnow() + timedelta(hours=1),
        )
        s.add(sched_a)
        await s.commit()
        for o in (conn_a, conn_b, sched_a):
            await s.refresh(o)
            s.expunge(o)

    transport = ASGITransport(app=app)

    async def _login(email: str, password: str, org_id) -> AsyncClient:
        c = AsyncClient(transport=transport, base_url="http://test")
        r = await c.post(
            "/api/auth/login", data={"username": email, "password": password}
        )
        assert r.status_code == 204
        c.headers["X-Org-Id"] = str(org_id)
        return c

    clients = {
        "admin_a": await _login("sched-admin@example.com", "pass-9999", org_a.id),
        "member_a": await _login("sched-member@example.com", "pass-9999", org_a.id),
        "viewer_a": await _login("sched-viewer@example.com", "pass-9999", org_a.id),
        "admin_b": await _login("sched-other@example.com", "pass-9999", org_b.id),
    }

    yield {"clients": clients, "conn_a": conn_a, "conn_b": conn_b, "sched_a": sched_a}

    for c in clients.values():
        await c.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    await _truncate_all()


class TestTenantIsolation:
    async def test_org_b_cannot_see_org_a_schedule(self, schedule_role_world):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"]["admin_b"].get(
            f"/api/connections/{cid}/schedule"
        )
        assert r.status_code == 404

    async def test_org_b_cannot_create_against_org_a_connection(
        self, schedule_role_world,
    ):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"]["admin_b"].post(
            f"/api/connections/{cid}/schedule",
            json={"cadence": "daily", "hour_utc": 2},
        )
        assert r.status_code == 404


class TestRBAC:
    @pytest.mark.parametrize("role", ["admin_a", "member_a", "viewer_a"])
    async def test_get_allowed_for_all_roles(self, schedule_role_world, role):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"][role].get(
            f"/api/connections/{cid}/schedule"
        )
        assert r.status_code == 200

    @pytest.mark.parametrize("role,expected", [
        ("admin_a", 200),  # PATCH allowed
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_patch_admin_only(self, schedule_role_world, role, expected):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"][role].patch(
            f"/api/connections/{cid}/schedule", json={"paused": True},
        )
        assert r.status_code == expected

    @pytest.mark.parametrize("role,expected", [
        ("admin_a", 204),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_delete_admin_only(self, schedule_role_world, role, expected):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"][role].delete(
            f"/api/connections/{cid}/schedule"
        )
        assert r.status_code == expected

    @pytest.mark.parametrize("role,expected", [
        ("admin_a", 200),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_pause_admin_only(self, schedule_role_world, role, expected):
        cid = str(schedule_role_world["conn_a"].id)
        r = await schedule_role_world["clients"][role].post(
            f"/api/connections/{cid}/schedule/pause"
        )
        assert r.status_code == expected
